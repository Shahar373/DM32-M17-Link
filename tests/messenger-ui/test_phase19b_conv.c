/* SPDX-License-Identifier: MIT */
/*
 * Phase 19B.1 conversation correctness (docs/phase19b/CONVERSATION_MODEL.md, BROADCAST_HANDLING.md). HOST test of the
 * messenger store (destination class of received messages, save-image migration) and the view model (m17l_conv):
 * incoming and outgoing broadcasts, direct messages, unknown sender, unknown destination, repeated contact, several
 * channels and routes, a deleted contact alias, missing stamps, duplicate records and ordering. Every operation here is
 * local: the fake radio counts packets, and no step may hand one over unless the test sends on purpose.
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
static bool nocall;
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
static uint64_t f_own(void *ctx) { (void)ctx; return nocall ? 0 : a("N0SIM"); }
static uint32_t f_now(void *ctx) { (void)ctx; return now; }

static m17l_msgr_t M;
static m17l_conv_state_t S;
#define BC M17L_CONV_BCAST

static void reset(void)
{
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = f_send;
    o.own = f_own;
    o.now_ms = f_now;
    nocall = false;
    m17l_msgr_init(&M, &o, NULL);
    m17l_conv_state_init(&S);
    now = 1000;
    sends = 0;
}

/* a received SMS from src to dst (0: to this radio) */
static void sms(uint64_t src, uint64_t dst, const char *text)
{
    now += 1000;
    m17l_msgr_rx_sms(&M, src, dst ? dst : f_own(NULL), text);
}
/* a received M17Link VD text (packet), id given (a repeated id is a duplicate) */
static void vd(uint64_t src, uint64_t dst, uint16_t id, const char *text)
{
    m17l_vd_msg_t m;
    uint8_t enc[M17L_VD_MSG_MAX];
    now += 1000;
    memset(&m, 0, sizeof m);
    m.type = M17L_VD_TEXT;
    m.id = id;
    CHECK(m17l_vd_set_text(&m, text));
    CHECK(m17l_msgr_rx_packet(&M, src, dst ? dst : f_own(NULL), enc, m17l_vd_encode(&m, enc)));
}

static unsigned list(uint8_t rows[M17L_CONV_ROWS])
{
    return m17l_conv_list(&M, &S, M17L_CF_ALL, 0, now, rows);
}
static bool listed(uint64_t peer)
{
    uint8_t rows[M17L_CONV_ROWS];
    unsigned n = list(rows);
    for (unsigned i = 0; i < n; i++)
        if (m17l_conv_row_peer(&M, rows[i], 0) == peer)
            return true;
    return false;
}
static unsigned thread_n(uint64_t peer)
{
    uint8_t rows[M17L_CONV_ROWS];
    return m17l_conv_thread(&M, peer, rows);
}

static void test_incoming_broadcast(void)
{
    reset();
    sms(a("4X1ABC"), BC, "net check");
    vd(a("4Z5XYZ"), BC, 7, "copy all");
    const m17l_msg_t *e0 = m17l_msgr_inbox_at(&M, 0), *e1 = m17l_msgr_inbox_at(&M, 1);
    CHECK(e0->dst == M17L_DST_BCAST && (e0->flags & M17L_MSG_F_BCAST) && e0->peer == a("4Z5XYZ"));
    CHECK(e1->dst == M17L_DST_BCAST && e1->peer == a("4X1ABC"));      /* the sender is kept */
    CHECK(m17l_conv_peer(e0) == BC && m17l_conv_peer(e1) == BC);
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(list(rows) == 1 && m17l_conv_row_peer(&M, rows[0], 0) == BC);
    CHECK(thread_n(BC) == 2 && !listed(a("4X1ABC")) && !listed(a("4Z5XYZ")));
    m17l_conv_sum_t s;
    m17l_conv_summary(&M, &S, BC, 0, now, &s);
    CHECK(s.total == 2 && s.unread == 2);
    CHECK(m17l_conv_mark_read(&M, BC) == 2 && M.unread == 0);
    CHECK(sends == 0);
}

static void test_outgoing_broadcast(void)
{
    reset();
    uint32_t l = m17l_msgr_send_text(&M, BC, "to everyone", M17L_VIA_PACKET);
    CHECK(l != 0 && sends == 1);                       /* the explicit send of this test */
    sms(a("4X1ABC"), BC, "reply to all");
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(list(rows) == 1 && thread_n(BC) == 2);       /* mine and theirs in one Everyone chat */
    const m17l_msg_t *out = m17l_msgr_find(&M, l);
    CHECK(out->dst == M17L_DST_UNKNOWN && !(out->flags & M17L_MSG_F_BCAST) && m17l_conv_peer(out) == BC);
    CHECK(sends == 1);
}

static void test_direct(void)
{
    reset();
    sms(a("4X1ABC"), 0, "to you");
    vd(a("4X1ABC"), 0, 9, "again");
    const m17l_msg_t *e = m17l_msgr_inbox_at(&M, 0);
    CHECK(e->dst == M17L_DST_ME && !(e->flags & M17L_MSG_F_BCAST) && m17l_conv_peer(e) == a("4X1ABC"));
    CHECK(listed(a("4X1ABC")) && !listed(BC) && thread_n(a("4X1ABC")) == 2);
    /* the same station's direct and broadcast messages are two conversations: theirs and Everyone */
    sms(a("4X1ABC"), BC, "to all");
    CHECK(listed(BC) && thread_n(a("4X1ABC")) == 2 && thread_n(BC) == 1);
    /* a direct message to another station is taken only while this radio has no callsign */
    nocall = true;
    sms(a("4Z5XYZ"), a("4X9OTH"), "not for me");
    CHECK(m17l_msgr_inbox_at(&M, 0)->dst == M17L_DST_OTHER);
    nocall = false;
    unsigned n = M.n_inbox;
    sms(a("4Z5XYZ"), a("4X9OTH"), "not for me either");
    CHECK(M.n_inbox == n && M.c.rx_not_for_us == 1);
    CHECK(sends == 0);
}

static void test_unknown_sender(void)
{
    reset();
    sms(0, 0, "who sent this?");
    sms(0, BC, "anonymous to all");
    const m17l_msg_t *e = m17l_msgr_inbox_at(&M, 1);
    CHECK(e->peer == 0 && m17l_conv_peer(e) == M17L_CONV_UNKNOWN);
    CHECK(listed(M17L_CONV_UNKNOWN) && listed(BC));      /* not left out of the list any more */
    CHECK(!m17l_conv_writable(M17L_CONV_UNKNOWN) && m17l_conv_writable(BC) && m17l_conv_writable(a("4X1ABC")));
    CHECK(m17l_conv_mark_read(&M, M17L_CONV_UNKNOWN) == 1);
    CHECK(m17l_conv_delete(&M, &S, M17L_CONV_UNKNOWN, false) == 1 && listed(BC) && !listed(M17L_CONV_UNKNOWN));
    char call[12];
    m17l_addr_text(M17L_CONV_UNKNOWN, call);
    CHECK(call[0] == '#');                               /* never shown as a callsign */
    CHECK(sends == 0);
}

static void test_unknown_destination_and_migration(void)
{
    static uint8_t img[M17L_MSGR_IMG_MAX];
    reset();
    sms(a("4X1ABC"), BC, "bcast");
    sms(a("4X1ABC"), 0, "direct");
    size_t n = m17l_msgr_save(&M, img, sizeof img);
    CHECK(n > 0 && img[4] == (M17L_MSGR_SIZES_DEFAULT ? 1 : 2));   /* the version does not change */
    CHECK(img[7] & M17L_MSGR_IMG_DST);
    reset();
    CHECK(m17l_msgr_load(&M, img, n));
    CHECK(M.inbox[1].dst == M17L_DST_BCAST && m17l_conv_peer(&M.inbox[1]) == BC);
    CHECK(M.inbox[0].dst == M17L_DST_STATION && m17l_conv_peer(&M.inbox[0]) == a("4X1ABC"));
    /* an image written before Phase 19B (no header bit): destinations not recorded, a stray flag is not trusted */
    img[7] &= (uint8_t)~M17L_MSGR_IMG_DST;
    uint32_t crc = m17l_crc32(img, n - 4);
    img[n - 4] = (uint8_t)(crc >> 24), img[n - 3] = (uint8_t)(crc >> 16), img[n - 2] = (uint8_t)(crc >> 8);
    img[n - 1] = (uint8_t)crc;
    reset();
    CHECK(m17l_msgr_load(&M, img, n));
    CHECK(M.inbox[0].dst == M17L_DST_UNKNOWN && M.inbox[1].dst == M17L_DST_UNKNOWN);
    CHECK(!(M.inbox[1].flags & M17L_MSG_F_BCAST) && m17l_conv_peer(&M.inbox[1]) == a("4X1ABC"));
    CHECK(strcmp(M.inbox[1].text, "bcast") == 0);        /* historical messages stay readable */
    /* mixed: one unknown and one new message: the image does not claim the unknown one's destination */
    sms(a("4Z5XYZ"), BC, "new bcast");
    n = m17l_msgr_save(&M, img, sizeof img);
    CHECK(n > 0 && !(img[7] & M17L_MSGR_IMG_DST));
    reset();
    CHECK(m17l_msgr_load(&M, img, n) && M.inbox[0].dst == M17L_DST_UNKNOWN && M.inbox[2].dst == M17L_DST_UNKNOWN);
    CHECK(sends == 0);
}

static void test_repeated_contact_and_channels(void)
{
    reset();
    /* one station: SMS on one channel, a VD packet on another, a voice+data slot later: one conversation. The store
     * keeps no channel, so a channel change cannot split it */
    sms(a("4X1ABC"), 0, "on channel 1");
    vd(a("4X1ABC"), 0, 21, "on channel 5");
    vd(a("4X1ABC"), 0, 22, "and again");
    sms(a("4X1ABC"), 0, "back on 1");
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(list(rows) == 1 && thread_n(a("4X1ABC")) == 4);
    m17l_conv_sum_t s;
    m17l_conv_summary(&M, &S, a("4X1ABC"), 0, now, &s);
    CHECK(s.total == 4 && s.unread == 4 && m17l_conv_msg(&M, s.last) == m17l_msgr_inbox_at(&M, 0));
    CHECK(sends == 0);
}

/* the contact name callback: a contact that existed, then was deleted (its alias gone) */
static bool alias_on = true;
static bool f_name(void *ctx, uint64_t addr, char *out, size_t cap)
{
    (void)ctx;
    if (!alias_on || addr != a("4X1ABC"))
        return false;
    snprintf(out, cap, "Dana");
    return true;
}

static void test_deleted_alias(void)
{
    reset();
    sms(a("4X1ABC"), 0, "hello");
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(m17l_conv_search(&M, "dana", f_name, NULL, rows) == 1);
    alias_on = false;      /* the contact is deleted: the conversation stays, by its address */
    CHECK(m17l_conv_search(&M, "dana", f_name, NULL, rows) == 0);
    CHECK(m17l_conv_search(&M, "4x1abc", f_name, NULL, rows) == 1 && listed(a("4X1ABC")));
    alias_on = true;
    CHECK(sends == 0);
}

static void test_missing_timestamp_and_order(void)
{
    reset();
    sms(a("4X1OLD"), 0, "from before the restart");
    M.inbox[0].at_ms = 0;
    sms(a("4X1ABC"), 0, "newer");
    sms(a("4Z5XYZ"), BC, "newest, to all");
    uint8_t rows[M17L_CONV_ROWS];
    CHECK(list(rows) == 3);
    CHECK(m17l_conv_row_peer(&M, rows[0], 0) == BC && m17l_conv_row_peer(&M, rows[1], 0) == a("4X1ABC"));
    CHECK(m17l_conv_row_peer(&M, rows[2], 0) == a("4X1OLD"));      /* no stamp: oldest */
    /* a favorite goes first whatever its age */
    CHECK(m17l_conv_set_fav_peer(&S, a("4X1OLD"), true));
    CHECK(list(rows) == 3 && m17l_conv_row_peer(&M, rows[0], 0) == a("4X1OLD"));
    /* inside a thread: oldest first, the unstamped one before all */
    sms(a("4X1OLD"), 0, "now with a stamp");
    uint8_t t[M17L_CONV_ROWS];
    CHECK(m17l_conv_thread(&M, a("4X1OLD"), t) == 2 && m17l_conv_msg(&M, t[0])->at_ms == 0);
    /* the 32-bit clock wraps: still ordered */
    reset();
    now = 0xFFFFF000u;
    sms(a("4X1ABC"), 0, "before the wrap");
    now = 0x00000100u;
    sms(a("4Z5XYZ"), 0, "after the wrap");
    CHECK(list(rows) == 2 && m17l_conv_row_peer(&M, rows[0], 0) == a("4Z5XYZ"));
    CHECK(sends == 0);
}

static void test_duplicates(void)
{
    reset();
    vd(a("4X1ABC"), BC, 40, "once");
    vd(a("4X1ABC"), BC, 40, "once");     /* the same VD id again: a duplicate, not stored twice */
    CHECK(M.n_inbox == 1 && M.c.rx_dup == 1 && thread_n(BC) == 1);
    /* standard SMS carries no id: two identical texts are two messages, shown as received */
    sms(a("4X1ABC"), 0, "same text");
    sms(a("4X1ABC"), 0, "same text");
    CHECK(thread_n(a("4X1ABC")) == 2);
    CHECK(sends == 0);
}

static void test_full_store_order(void)
{
    reset();
    char t[16];
    for (unsigned i = 0; i < M17L_MSGR_INBOX + 3u; i++) {
        snprintf(t, sizeof t, "m%u", i);
        sms(a(i % 2 ? "4X1ABC" : "4Z5XYZ"), i % 3 ? 0 : BC, t);
    }
    CHECK(M.n_inbox == M17L_MSGR_INBOX && M.c.inbox_evicted == 3);
    uint8_t rows[M17L_CONV_ROWS];
    unsigned n = list(rows);
    CHECK(n == 3);
    for (unsigned i = 1; i < n; i++)
        CHECK(!m17l_conv_newer(m17l_conv_msg(&M, rows[i]), m17l_conv_msg(&M, rows[i - 1])));
    CHECK(sends == 0);
}

int main(void)
{
    test_incoming_broadcast();
    test_outgoing_broadcast();
    test_direct();
    test_unknown_sender();
    test_unknown_destination_and_migration();
    test_repeated_contact_and_channels();
    test_deleted_alias();
    test_missing_timestamp_and_order();
    test_duplicates();
    test_full_store_order();
    printf("phase19b conversations: %d checks, %d failed\n", checks, fails);
    return fails != 0;
}
