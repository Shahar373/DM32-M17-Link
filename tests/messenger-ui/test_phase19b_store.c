/* SPDX-License-Identifier: MIT */
/*
 * Phase 19B.4 storage adapter (docs/phase19b/STORAGE_ADAPTER.md). SIMULATION: the messenger's local data on the
 * Phase 18A record model over synthetic NOR (m17s_sim). No radio flash is touched and nothing is transmitted: the
 * fake radio counts packets and every case checks the count stays 0.
 * Cases: restart round trip, HELD after a restart, migration of a Phase 18A record, partial and corrupt records,
 * storage unavailable and foreign, storage full (retention keeps favorites), and saves cut at every write.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "m17l_apps.h"
#include "m17l_conv.h"
#include "m17l_m17m.h"
#include "m17a.h"
#include "m17s.h"
#include "m17s_model.h"
#include "m17s_sim.h"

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
    if (!m17l_addr_parse(call, &v))
        exit(2);
    return v;
}
static uint64_t f_own(void *ctx) { (void)ctx; return a("N0SIM"); }
static uint32_t f_now(void *ctx) { (void)ctx; return now; }

static m17l_msgr_t M;
static m17l_conv_state_t S;
static m17la_model_t X;
static m17la_t A;
static m17la_report_t R;

static m17s_sim_t F;
static m17s_dev_t D;
static m17s_t ST;
static m17m_t MM;
static m17s_cfg_t C;
static unsigned char work[4096] __attribute__((aligned(8)));
#define BC M17L_CONV_BCAST

static void model(void)
{
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send;
    o.own = f_own;
    o.now_ms = f_now;
    m17l_msgr_init(&M, &o, NULL);
    m17l_conv_state_init(&S);
    memset(&X, 0, sizeof X);
    X.msgr = &M;
    X.st = &S;
}

static void flash(uint32_t sectors, const m17s_cat_t *cats)
{
    m17s_sim_free(&F);
    m17s_sim_init(&F, 4096, sectors, 256, 4, 19);
    m17s_sim_dev(&F, &D);
    memset(&C, 0, sizeof C);
    C.work = work;
    C.work_size = sizeof work;
    C.cats = cats;
    CHECK(m17s_mount(&ST, &D, &C) == M17S_OK);
    CHECK(m17m_open(&MM, &ST) == M17S_OK);
    m17la_init(&A, &MM);
}

/* power cycle: a new RAM model, the store mounted again, everything loaded */
static int restart(void)
{
    m17s_sim_power_on(&F);
    model();
    int r = m17s_mount(&ST, &D, &C);
    if (r == M17S_OK)
        r = m17m_open(&MM, &ST);
    m17la_init(&A, r == M17S_OK ? &MM : NULL);
    m17la_load(&A, &X, &R);
    return r;
}

static void sms(uint64_t src, uint64_t dst, const char *t)
{
    now += 1000;
    m17l_msgr_rx_sms(&M, src, dst, t);
}

static const m17l_msg_t *find_in(const char *text)
{
    for (unsigned i = 0; i < M.n_inbox; i++)
        if (strcmp(M.inbox[i].text, text) == 0)
            return &M.inbox[i];
    return NULL;
}
static const m17l_msg_t *find_out(const char *text)
{
    for (unsigned i = 0; i < M.n_sent; i++)
        if (strcmp(M.sent[i].text, text) == 0)
            return &M.sent[i];
    return NULL;
}

static void fill(void)
{
    sms(a("4X1ABC"), a("N0SIM"), "שלום, מה שלומך?");
    sms(a("4Z5XYZ"), BC, "net check");
    sms(0, a("N0SIM"), "anon");
    sms(a("4X1ABC"), a("N0SIM"), "second");
    CHECK(m17l_msgr_send_text(&M, a("4X1ABC"), "קיבלתי", M17L_VIA_PACKET) != 0);
    m17l_msgr_tx_result(&M, tok, true);
    CHECK(m17l_msgr_send_text(&M, BC, "Copy all", M17L_VIA_PACKET) != 0);
    m17l_msgr_tx_result(&M, tok, true);
    (void)m17l_msgr_mark_read(&M, find_in("second")->local);
    (void)m17l_conv_set_fav_msg(&S, find_in("net check")->local, true);
    (void)m17l_conv_set_fav_peer(&S, a("4X1ABC"), true);
    (void)m17l_conv_set_fav_peer(&S, BC, true);
    S.filter = M17L_CF_UNREAD;
    m17l_msgr_quick_defaults(&M);
    CHECK(m17l_msgr_set_quick(&M, 1, "אני בדרך"));
    CHECK(m17l_msgr_quick_move(&M, 1, 0));
    (void)m17l_conv_set_qfav(&S, M.quick_id[0], true);
    X.quick_sel = M.quick_id[2];
    X.drafts[0].peer = a("4Z5XYZ");
    strcpy(X.drafts[0].text, "טיוטה");
    X.drafts[3].peer = BC;
    strcpy(X.drafts[3].text, "to all");
    X.aliases[0].addr = a("4X1ABC");
    strcpy(X.aliases[0].alias, "דני");
    X.aliases[1].addr = a("4X6NEW");    /* a station that never wrote */
    strcpy(X.aliases[1].alias, "Avi");
}

static void test_roundtrip(void)
{
    model();
    flash(16, NULL);
    sends = 0;
    fill();
    unsigned sent_before = sends;
    uint8_t rows0[M17L_CONV_ROWS];
    unsigned convs = m17l_conv_list(&M, &S, M17L_CF_ALL, 0, now, rows0);
    char q0[64], q1[64];
    snprintf(q0, sizeof q0, "%s", M.quick[0]);
    snprintf(q1, sizeof q1, "%s", M.quick[1]);
    uint8_t id0 = M.quick_id[0], sel = X.quick_sel;
    CHECK(m17la_save(&A, &X) == M17S_OK);
    CHECK(m17la_save(&A, &X) == M17S_OK);   /* nothing changed: no new message records */
    CHECK(m17m_msg_count(&MM) == 6);
    CHECK(restart() == M17S_OK);
    CHECK(R.status == M17S_OK && R.msgs_loaded == 6 && R.held == 0);
    CHECK(M.n_inbox == 4 && M.n_sent == 2);
    CHECK(M.inbox[0].text[0] == 's');     /* newest first */
    const m17l_msg_t *he = find_in("שלום, מה שלומך?"), *nc = find_in("net check"), *an = find_in("anon");
    CHECK(he && he->peer == a("4X1ABC") && he->dst == M17L_DST_STATION && (he->flags & M17L_MSG_F_UNREAD));
    CHECK(nc && nc->peer == a("4Z5XYZ") && nc->dst == M17L_DST_BCAST && m17l_conv_peer(nc) == BC);
    CHECK(an && an->peer == 0 && m17l_conv_peer(an) == M17L_CONV_UNKNOWN);
    CHECK(!(find_in("second")->flags & M17L_MSG_F_UNREAD));
    CHECK(M.unread == 3);
    CHECK(m17l_conv_fav_msg(&S, nc->local) && !m17l_conv_fav_msg(&S, he->local));
    CHECK(m17l_conv_fav_peer(&S, a("4X1ABC")) && m17l_conv_fav_peer(&S, BC) && !m17l_conv_fav_peer(&S, a("4Z5XYZ")));
    CHECK(S.filter == M17L_CF_UNREAD);
    const m17l_msg_t *o1 = find_out("קיבלתי"), *o2 = find_out("Copy all");
    CHECK(o1 && o1->peer == a("4X1ABC") && o1->state == M17L_MSG_SENT);
    CHECK(o2 && o2->peer == BC && m17l_conv_peer(o2) == BC);
    CHECK(strcmp(M.quick[0], q0) == 0 && strcmp(M.quick[1], q1) == 0 && M.quick_id[0] == id0);
    CHECK(strcmp(M.quick[0], "אני בדרך") == 0);
    CHECK(m17l_conv_qfav(&S, id0) && X.quick_sel == sel);
    CHECK(R.drafts == 2 && X.drafts[0].peer == a("4Z5XYZ") && strcmp(X.drafts[0].text, "טיוטה") == 0);
    CHECK(X.drafts[3].peer == BC && strcmp(X.drafts[3].text, "to all") == 0);
    CHECK(R.aliases == 2);
    bool dani = false, avi = false;
    for (unsigned i = 0; i < M17LA_ALIASES; i++) {
        dani |= X.aliases[i].addr == a("4X1ABC") && strcmp(X.aliases[i].alias, "דני") == 0;
        avi |= X.aliases[i].addr == a("4X6NEW") && strcmp(X.aliases[i].alias, "Avi") == 0;
    }
    CHECK(dani && avi);
    /* conversations rebuild the same way after the restart */
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(convs == 3 && m17l_conv_list(&M, &S, M17L_CF_ALL, 0, now, rows) == convs); /* 4X1ABC, Everyone, unknown */
    CHECK(sends == sent_before);    /* save, restart and load hand nothing to the radio */

    /* a change after the restart: one message deleted, an alias deleted, a favorite cleared */
    CHECK(m17l_msgr_delete(&M, find_in("anon")->local));
    X.aliases[0].addr = 0;
    X.aliases[1].addr = 0;
    (void)m17l_conv_set_fav_peer(&S, a("4X1ABC"), false);
    CHECK(m17la_save(&A, &X) == M17S_OK);
    CHECK(m17m_msg_count(&MM) == 5);
    CHECK(restart() == M17S_OK);
    CHECK(R.msgs_loaded == 5 && find_in("anon") == NULL && R.aliases == 0);
    CHECK(!m17l_conv_fav_peer(&S, a("4X1ABC")) && m17l_conv_fav_peer(&S, BC));
    CHECK(sends == sent_before);
}

static void test_held(void)
{
    model();
    flash(16, NULL);
    sends = 0;
    /* a packet handed to the radio without a result yet, and a message the operator queued (QUEUED, as the voice
     * route leaves it until the next PTT) */
    CHECK(m17l_msgr_send_text(&M, a("4Z5XYZ"), "in flight", M17L_VIA_PACKET) != 0);
    CHECK(m17l_msgr_send_text(&M, a("4X1ABC"), "waiting for PTT", M17L_VIA_PACKET) != 0);
    m17l_msgr_tx_result(&M, tok, true);
    M.sent[0].state = M17L_MSG_QUEUED;     /* the state the voice route leaves; the vtx queue is not in this test */
    unsigned s0 = sends;
    CHECK(find_out("in flight")->state == M17L_MSG_SENDING);
    CHECK(m17la_save(&A, &X) == M17S_OK);
    CHECK(restart() == M17S_OK);
    CHECK(R.held == 2);
    CHECK(m17m_held_count(&MM) == 2);
    const m17l_msg_t *w = find_out("waiting for PTT"), *f = find_out("in flight");
    CHECK(w && w->state == M17L_MSG_FAILED && w->why == M17L_WHY_NONE);
    m17l_ds_info_t d = m17l_conv_ds(w, true, now, false, M17L_CONV_RECEIPT_WAIT_MS);
    CHECK(d.state == M17L_DS_UNCERTAIN && d.why == M17L_DSW_RESTART);
    CHECK(f && f->state == M17L_MSG_FAILED);
    for (int i = 0; i < 20; i++) {
        now += 1000;
        m17l_msgr_poll(&M);     /* time passes: nothing is sent again by itself */
    }
    CHECK(sends == s0);
    /* the next save stores FAILED: after a second restart it is still not waiting, and still not sent */
    CHECK(m17la_save(&A, &X) == M17S_OK);
    CHECK(restart() == M17S_OK);
    CHECK(R.held == 0 && m17m_held_count(&MM) == 0);
    CHECK(find_out("in flight")->state == M17L_MSG_FAILED);
    /* only the operator sends it again */
    CHECK(m17l_msgr_resend(&M, find_out("in flight")->local));
    CHECK(sends == s0 + 1);
}

static void test_migration_and_partial(void)
{
    model();
    flash(16, NULL);
    /* records as Phase 18A wrote them: no conversation id, a time quality, an unknown future state */
    m17m_msg_t s;
    memset(&s, 0, sizeof s);
    strcpy(s.peer, "4X1ABC");
    strcpy(s.text, "old record");
    s.text_len = (uint16_t)strlen(s.text);
    s.flags = M17M_F_UNREAD;
    s.time = 123456;
    s.time_q = M17M_TQ_GPS;
    CHECK(m17m_msg_add(&MM, &s) == M17S_OK);
    /* a quick reply order naming a reply that is not stored, and a reply not in the order (an interrupted save) */
    uint8_t order[3] = { 42, 7, 0 };
    CHECK(m17m_set_put(&MM, M17M_G_UI, M17LA_TAG_QORDER, order, 3) == M17S_OK);
    CHECK(m17m_quick_put(&MM, 7, "Seven") == M17S_OK);
    CHECK(m17m_quick_put(&MM, 9, "Nine") == M17S_OK);
    CHECK(m17m_set_u8(&MM, M17M_G_UI, M17LA_TAG_QSEL, 42) == M17S_OK);   /* selects the missing one */
    CHECK(m17m_set_u8(&MM, M17M_G_UI, M17LA_TAG_FILTER, 77) == M17S_OK); /* out of range */
    /* a draft to a callsign that is not valid is dropped, not guessed */
    CHECK(m17m_draft_put(&MM, 2, "", "orphan") == M17S_OK);
    CHECK(restart() == M17S_OK);
    const m17l_msg_t *e = find_in("old record");
    CHECK(e && e->dst == M17L_DST_UNKNOWN && !(e->flags & M17L_MSG_F_BCAST) && (e->flags & M17L_MSG_F_UNREAD));
    CHECK(R.dst_not_recorded == 1);
    CHECK(m17l_conv_peer(e) == a("4X1ABC"));     /* grouped by its sender, the destination shown as not recorded */
    CHECK(R.quick == 2 && M.quick_id[0] == 7 && M.quick_id[1] == 9 && strcmp(M.quick[1], "Nine") == 0);
    CHECK(X.quick_sel == 0);
    CHECK(S.filter == M17L_CF_ALL);
    CHECK(R.drafts == 0);
}

static int find_rec(void *ctx, const m17s_info_t *info)
{
    uint32_t *addr = ctx;
    if (*addr == 0)
        *addr = info->addr;
    return 0;
}

static void test_corrupt(void)
{
    model();
    flash(16, NULL);
    sms(a("4X1ABC"), a("N0SIM"), "one");
    sms(a("4X1ABC"), a("N0SIM"), "two");
    sms(a("4X1ABC"), a("N0SIM"), "three");
    CHECK(m17la_save(&A, &X) == M17S_OK);
    uint32_t addr = 0;
    (void)m17s_iter(&ST, M17M_T_MSG, find_rec, &addr);
    CHECK(addr != 0);
    m17s_sim_flip(&F, addr + M17S_REC_HDR + 4u, 3);   /* one bit of the oldest message's payload */
    CHECK(restart() == M17S_OK);
    CHECK(R.status == M17S_OK);
    CHECK(R.msgs_loaded + R.msgs_skipped_corrupt + R.msgs_skipped_invalid >= 2);
    CHECK(R.msgs_loaded >= 2 && R.msgs_loaded <= 3);
    for (unsigned i = 0; i < M.n_inbox; i++)
        CHECK(strcmp(M.inbox[i].text, "one") == 0 || strcmp(M.inbox[i].text, "two") == 0 ||
              strcmp(M.inbox[i].text, "three") == 0);   /* never a damaged text */
}

static void test_unavailable(void)
{
    model();
    m17la_init(&A, NULL);
    sends = 0;
    sms(a("4X1ABC"), a("N0SIM"), "kept in RAM");
    CHECK(m17la_save(&A, &X) == M17S_ERR_IO);
    CHECK(M.n_inbox == 1);                       /* the RAM model is untouched by a failed save */
    CHECK(m17la_load(&A, &X, &R) == M17S_ERR_IO);
    CHECK(R.msgs_loaded == 0 && M.n_inbox == 0 && M.quick_id[0] != 0);  /* a new radio: built-in replies */
    /* an area holding someone else's data: m17s refuses to mount; the adapter runs without storage */
    m17s_sim_free(&F);
    m17s_sim_init(&F, 4096, 8, 256, 4, 3);
    m17s_sim_dev(&F, &D);
    uint8_t junk[64];
    memset(junk, 0x5A, sizeof junk);
    CHECK(D.prog(D.ctx, 0, junk, sizeof junk) == 0);
    CHECK(restart() == M17S_ERR_FOREIGN);
    CHECK(R.status == M17S_ERR_IO && A.unavailable);
    CHECK(m17la_save(&A, &X) == M17S_ERR_IO);
    CHECK(sends == 0);
}

static void test_full(void)
{
    /* a message quota smaller than a full inbox: m17m retention drops the oldest records that are not favorites.
     * The RAM inbox still shows them (the store mirrors it; a record retention removed is not written again) */
    static const m17s_cat_t cats[] = { { M17M_T_MSG, 900 }, { 0, 0 } };
    model();
    flash(16, cats);
    sends = 0;
    sms(a("4X1ABC"), a("N0SIM"), "favorite, keep me");
    (void)m17l_conv_set_fav_msg(&S, M.inbox[0].local, true);
    CHECK(m17la_save(&A, &X) == M17S_OK);
    char t[80];
    for (int i = 0; i < 11; i++) {
        snprintf(t, sizeof t, "message number %02d with some padding text to fill the quota", i);
        sms(a("4Z5XYZ"), a("N0SIM"), t);
        CHECK(m17la_save(&A, &X) == M17S_OK);
    }
    CHECK(MM.retention_deleted > 0);
    (void)m17l_msgr_mark_read(&M, M.inbox[M.n_inbox - 1].local);   /* a change to messages retention removed */
    for (unsigned i = 0; i < M.n_inbox; i++)
        (void)m17l_msgr_mark_read(&M, M.inbox[i].local);
    CHECK(m17la_save(&A, &X) == M17S_OK);
    CHECK(m17la_save(&A, &X) == M17S_OK);
    CHECK(restart() == M17S_OK);
    CHECK(R.status == M17S_OK);
    const m17l_msg_t *f = find_in("favorite, keep me");
    CHECK(f != NULL && m17l_conv_fav_msg(&S, f->local));        /* the favorite survived retention */
    CHECK(R.msgs_loaded == m17m_msg_count(&MM) && R.msgs_loaded < 12);
    CHECK(find_in("message number 10 with some padding text to fill the quota") != NULL);   /* the newest */
    /* a store with no room at all: the save reports it, the RAM model stays as it was */
    model();
    flash(3, NULL);
    for (int i = 0; i < 12; i++) {
        char big[M17L_MSGR_TEXT + 1];
        memset(big, 'a' + i, M17L_MSGR_TEXT);
        big[M17L_MSGR_TEXT] = '\0';
        sms(a("4Z5XYZ"), a("N0SIM"), big);
    }
    int r = M17S_OK;
    for (int k = 0; k < 40 && r == M17S_OK; k++) {
        for (unsigned i = 0; i < M17L_MSGR_QUICK; i++) {
            char q[16];
            snprintf(q, sizeof q, "q%d-%u", k, i);
            (void)m17l_msgr_set_quick(&M, i, q);
        }
        r = m17la_save(&A, &X);
    }
    CHECK(r == M17S_OK || r == M17S_ERR_FULL || r == M17S_ERR_QUOTA);
    CHECK(M.n_inbox == M17L_MSGR_INBOX);
    CHECK(sends == 0);
}

/* a save cut at its k-th flash operation: after power returns the store mounts, the load succeeds and holds either
 * the old or the new version of each record, never a half-written one */
static void test_interrupted(void)
{
    unsigned cuts = 0, ok_after = 0;
    for (int k = 0; k < 60; k++) {
        model();
        flash(16, NULL);
        sms(a("4X1ABC"), a("N0SIM"), "base one");
        sms(a("4Z5XYZ"), BC, "base two");
        m17l_msgr_quick_defaults(&M);
        CHECK(m17la_save(&A, &X) == M17S_OK);
        /* the change: two new messages, a read mark, a quick reply edited, a draft */
        sms(a("4X1ABC"), a("N0SIM"), "new one");
        sms(a("4X1ABC"), a("N0SIM"), "new two");
        (void)m17l_msgr_mark_read(&M, find_in("base one")->local);
        (void)m17l_msgr_set_quick(&M, 0, "תודה רבה");
        X.drafts[0].peer = a("4X1ABC");
        strcpy(X.drafts[0].text, "draft");
        m17s_sim_cut_after(&F, k, k % 2 ? M17S_CUT_SCATTER : M17S_CUT_PREFIX);
        int r = m17la_save(&A, &X);
        if (r != M17S_OK)
            cuts++;
        CHECK(restart() == M17S_OK);
        CHECK(R.status == M17S_OK);
        CHECK(R.msgs_loaded >= 2 && R.msgs_loaded <= 4);
        CHECK(find_in("base one") != NULL && find_in("base two") != NULL);
        CHECK(find_in("base two")->dst == M17L_DST_BCAST);
        for (unsigned i = 0; i < M.n_inbox; i++)
            CHECK(m17m_utf8_valid(M.inbox[i].text, (uint32_t)strlen(M.inbox[i].text)));
        for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
            CHECK(M.quick_id[i] == 0 || m17l_conv_quick_check(M.quick[i]) == M17L_QT_OK);
        CHECK(strcmp(M.quick[0], "תודה רבה") == 0 || M.quick_id[0] != 0);
        /* the next save completes what the cut one left */
        if (m17la_save(&A, &X) == M17S_OK)
            ok_after++;
    }
    CHECK(cuts > 10);
    CHECK(ok_after == 60);
    printf("interrupted saves: %u of 60 cut, all 60 loaded and saved again\n", cuts);
}

/* review: a message loaded from an image without destinations (dst not recorded) must not come back "to one
 * station"; a received message loads as received; conversations past the 256th station keep favorite and alias */
static void test_legacy_dst_and_many_stations(void)
{
    model();
    flash(16, NULL);
    sms(a("4X1ABC"), a("N0SIM"), "legacy");
    M.inbox[0].dst = M17L_DST_UNKNOWN;     /* as m17l_msgr_load leaves it for an older image */
    CHECK(m17la_save(&A, &X) == M17S_OK);
    CHECK(restart() == M17S_OK);
    const m17l_msg_t *e = find_in("legacy");
    CHECK(e && e->dst == M17L_DST_UNKNOWN && R.dst_not_recorded == 1 && m17l_conv_peer(e) == a("4X1ABC"));
    CHECK(e && e->state == M17L_MSG_DELIVERED);

    model();
    flash(64, NULL);
    /* a long-lived store: conversation ids are never reused, so a station can hold id 300 */
    CHECK(m17m_conv_put(&MM, 300, "4X9LAST", 0, 0) == M17S_OK);
    uint64_t last = a("4X9LAST");
    sms(last, a("N0SIM"), "hi");
    CHECK(m17la_conv_id(&A, last) == 300);
    (void)m17l_conv_set_fav_peer(&S, last, true);
    X.aliases[0].addr = last;
    strcpy(X.aliases[0].alias, "Last");
    CHECK(m17la_save(&A, &X) == M17S_OK);
    CHECK(restart() == M17S_OK);
    CHECK(m17l_conv_fav_peer(&S, last) && R.aliases == 1 && X.aliases[0].addr == last);
    CHECK(sends == 0);
}

/* Phase 25.1: one persistence contract. The 19B adapter and the 18B application layer m17a@1.1 read each other's
 * stores: conversation flags (DIRECT is 0x04, never MUTED), fixed ids (1 Everyone, 2 unknown, stations from 16), and
 * ids are never reused across both writers (META 4). Then the combined restart scenarios the 18B/19B handoffs list:
 * an incoming broadcast after a restart goes to Everyone, and Hebrew search finds restored text (final letters). */
static void test_contract_m17a(void)
{
    model();
    flash(32, NULL);
    sms(a("4X1ABC"), a("N0SIM"), "direct one");
    sms(a("4Z5XYZ"), BC, "bcast one");
    (void)m17l_conv_set_fav_peer(&S, a("4X1ABC"), true);
    CHECK(m17la_save(&A, &X) == M17S_OK);

    /* the 18B layer reads the adapter's store */
    static m17a_t AA;
    m17a_report_t ar;
    CHECK(m17a_open(&AA, &ST) == M17S_OK);
    CHECK(m17a_recover(&AA, &ar) == M17S_OK);
    CHECK(ar.actions_resumed == 0 && !ar.loc_sharing);
    uint32_t c_abc = 0, c_all = 0, c_new = 0;
    CHECK(m17a_conv_for_peer(&AA, "4x1abc", false, &c_abc) == M17S_OK);
    CHECK(c_abc >= M17A_CONV_FIRST);
    uint8_t fl = 0xFF;
    CHECK(m17a_conv_get(&AA, c_abc, NULL, &fl, NULL, NULL) == M17S_OK);
    CHECK((fl & M17A_CF_DIRECT) && (fl & M17A_CF_FAVORITE) && !(fl & M17A_CF_MUTED));
    CHECK(AA.flags_dropped == 0);
    CHECK(m17a_conv_for_peer(&AA, "ALL", true, &c_all) == M17S_OK && c_all == M17A_CONV_EVERYONE);
    /* a station the 18B layer creates gets an id above the adapter's, never 1..15 */
    CHECK(m17a_conv_for_peer(&AA, "OH2NEW", true, &c_new) == M17S_OK && c_new > c_abc);
    /* the 18B layer deletes the newest conversation: the floor rises and the adapter never reuses its id */
    CHECK(m17a_conv_del(&AA, c_new) == M17S_OK);
    CHECK(m17la_conv_id(&A, a("4X7NXT")) > c_new);

    /* restart: the adapter loads what both wrote; an incoming broadcast after it is grouped under Everyone */
    CHECK(restart() == M17S_OK);
    CHECK(m17l_conv_fav_peer(&S, a("4X1ABC")));
    sms(a("4X6TT"), BC, "after restart");
    const m17l_msg_t *e = find_in("after restart");
    CHECK(e && m17l_conv_peer(e) == BC && e->peer == a("4X6TT"));
    /* Hebrew search over restored history: the query typed without the final letter */
    sms(a("4X1ABC"), a("N0SIM"), "שלום לכולם");
    CHECK(m17la_save(&A, &X) == M17S_OK);
    CHECK(restart() == M17S_OK);
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(m17l_conv_search(&M, "שלומ", NULL, NULL, rows) == 1);
    CHECK(sends == 0);
}

int main(void)
{
    test_roundtrip();
    test_held();
    test_migration_and_partial();
    test_corrupt();
    test_unavailable();
    test_full();
    test_interrupted();
    test_legacy_dst_and_many_stations();
    test_contract_m17a();
    m17s_sim_free(&F);
    printf("phase19b storage adapter: %d checks, %d failed\n", checks, fails);
    return fails != 0;
}
