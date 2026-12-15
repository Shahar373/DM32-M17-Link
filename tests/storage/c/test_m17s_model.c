/* SPDX-License-Identifier: MIT */
/* The application data model (m17m) on synthetic flash (SIMULATION). */
#include "m17s.h"
#include "m17s_model.h"
#include "m17s_sim.h"
#include "t_common.h"

static m17s_sim_t f;
static m17s_dev_t d;
static m17s_t s;
static m17m_t m;
static m17s_cfg_t c;

static void setup(uint32_t sectors, const m17s_cat_t *cats)
{
    m17s_sim_free(&f);
    m17s_sim_init(&f, 4096, sectors, 256, 4, 11);
    m17s_sim_dev(&f, &d);
    memset(&c, 0, sizeof(c));
    c.work = t_work;
    c.work_size = sizeof(t_work);
    c.cats = cats;
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    CHECK_EQ(m17m_open(&m, &s), M17S_OK);
}

static void reboot(void)
{
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    CHECK_EQ(m17m_open(&m, &s), M17S_OK);
}

static m17m_msg_t mk(const char *peer, const char *text, uint8_t flags, uint8_t state)
{
    m17m_msg_t x;
    memset(&x, 0, sizeof(x));
    strcpy(x.peer, peer);
    x.text_len = (uint16_t)strlen(text);
    memcpy(x.text, text, x.text_len);
    x.flags = flags;
    x.state = state;
    x.time = M17M_TIME_UNKNOWN;
    x.time_q = M17M_TQ_UNKNOWN;
    return x;
}

static void test_utf8(void)
{
    const char *he = "שלום, מה שלומך? 73";
    CHECK(m17m_utf8_valid(he, (uint32_t)strlen(he)));
    CHECK_EQ(m17m_utf8_chars(he, (uint32_t)strlen(he)), 18);
    const char *bad[] = { "\xC0\xAF", "\xE0\x80\xAF", "\xED\xA0\x80", "\xF4\x90\x80\x80", "\xD7", "\xFF", "a\x80" };
    for (unsigned i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
        CHECK(!m17m_utf8_valid(bad[i], (uint32_t)strlen(bad[i])));
    }
    CHECK(!m17m_utf8_valid("a\0b", 3));
    /* cutting never splits a Hebrew letter (2 bytes each) */
    char out[8];
    uint8_t fl;
    uint32_t n = m17m_utf8_sanitize((const uint8_t *)"אבגדה", 10, out, sizeof(out), &fl);
    CHECK_EQ(n, 6);
    CHECK(fl & M17M_F_CUT);
    CHECK(m17m_utf8_valid(out, n));
    char big[16];
    n = m17m_utf8_sanitize((const uint8_t *)"a\xFF" "b\xD7", 4, big, sizeof(big), &fl);
    CHECK(fl & M17M_F_SANITIZED);
    CHECK(m17m_utf8_valid(big, n));
    CHECK_EQ(n, 8);   /* a, U+FFFD, b, U+FFFD */
}

static void test_held_rounds(void)
{
    setup(32, NULL);
    /* the held count in rounds: 70 queued messages (more than one round of 32), some answered */
    uint32_t first_new = m.next_id;
    for (int i = 0; i < 70; i++) {
        m17m_msg_t q = mk("4X1ABC", "queued", M17M_F_OUT, M17M_ST_PENDING);
        CHECK_EQ(m17m_msg_add(&m, &q), M17S_OK);
    }
    CHECK_EQ(m17m_held_count(&m), 0);   /* this session's PENDING is not HELD */
    for (uint32_t id = first_new; id < first_new + 70u; id += 7u) {
        CHECK_EQ(m17m_msg_set_state(&m, id, M17M_ST_SENT), M17S_OK);   /* 10 answered */
    }
    reboot();
    CHECK_EQ(m17m_held_count(&m), 60);
    for (uint32_t id = first_new; id < first_new + 70u; id++) {
        m17m_msg_del(&m, id);
    }
    CHECK_EQ(m17m_held_count(&m), 0);

}

static void test_messages(void)
{
    setup(16, NULL);
    m17m_msg_t a = mk("4X1ABC", "שלום מהתחנה", M17M_F_UNREAD, M17M_ST_NONE);
    a.conv = 5;
    CHECK_EQ(m17m_msg_add(&m, &a), M17S_OK);
    CHECK_EQ(a.id, 1);
    m17m_msg_t b = mk("4x1abc", "reply", M17M_F_OUT | M17M_F_ACKREQ, M17M_ST_PENDING);
    CHECK_EQ(m17m_msg_add(&m, &b), M17S_OK);
    CHECK_EQ(b.id, 2);
    m17m_msg_t g;
    CHECK_EQ(m17m_msg_get(&m, 1, &g), M17S_OK);
    CHECK(strcmp(g.text, "שלום מהתחנה") == 0);
    CHECK_EQ(g.conv, 5);
    CHECK(strcmp(g.peer, "4X1ABC") == 0);
    CHECK_EQ(m17m_msg_get(&m, 2, &g), M17S_OK);
    CHECK_EQ(g.state, M17M_ST_PENDING);   /* this session: still pending */
    CHECK(strcmp(g.peer, "4X1ABC") == 0);  /* upper case */
    /* bad callsign or bad UTF-8 is refused */
    m17m_msg_t bad = mk("4X1 ABC", "x", 0, 0);
    CHECK_EQ(m17m_msg_add(&m, &bad), M17S_ERR_INVAL);
    bad = mk("4X1ABC", "\xD7", 0, 0);
    CHECK_EQ(m17m_msg_add(&m, &bad), M17S_ERR_INVAL);
    /* after a restart, a pending message is HELD: nothing is sent by itself */
    reboot();
    CHECK_EQ(m17m_held_count(&m), 1);
    CHECK_EQ(m17m_msg_get(&m, 2, &g), M17S_OK);
    CHECK_EQ(g.state, M17M_ST_HELD);
    CHECK_EQ(m17m_msg_set_state(&m, 2, M17M_ST_DELIVERED), M17S_OK);
    CHECK_EQ(m17m_msg_get(&m, 2, &g), M17S_OK);
    CHECK_EQ(g.state, M17M_ST_DELIVERED);
    /* the held count follows the delivery record, not the stored base state */
    reboot();
    CHECK_EQ(m17m_held_count(&m), 0);
    CHECK_EQ(m17m_msg_set_state(&m, 1, M17M_ST_PENDING), M17S_OK);   /* stored NONE, delivery record PENDING */
    reboot();
    CHECK_EQ(m17m_held_count(&m), 1);
    CHECK_EQ(m17m_msg_get(&m, 1, &g), M17S_OK);
    CHECK_EQ(g.state, M17M_ST_HELD);
    CHECK_EQ(m17m_msg_set_state(&m, 1, M17M_ST_NONE), M17S_OK);
    reboot();
    CHECK_EQ(m17m_held_count(&m), 0);
    CHECK_EQ(m17m_msg_set_flags(&m, 1, M17M_F_FAVORITE, M17M_F_UNREAD), M17S_OK);
    CHECK_EQ(m17m_msg_get(&m, 1, &g), M17S_OK);
    CHECK_EQ(g.flags, M17M_F_FAVORITE);
    CHECK_EQ(m17m_msg_get(&m, 2, &g), M17S_OK);
    CHECK_EQ(g.state, M17M_ST_DELIVERED);
    /* ids are never reused, even when the newest is deleted, across a restart */
    CHECK_EQ(m17m_msg_del(&m, 2), M17S_OK);
    reboot();
    m17m_msg_t x = mk("4X1ABC", "next", 0, 0);
    CHECK_EQ(m17m_msg_add(&m, &x), M17S_OK);
    CHECK_EQ(x.id, 3);
    uint32_t ids[8];
    CHECK_EQ(m17m_msg_list(&m, 0, ids, 8), 2);
    CHECK_EQ(ids[0], 3);
    CHECK_EQ(ids[1], 1);
    CHECK_EQ(m17m_msg_list(&m, 3, ids, 8), 1);
    CHECK_EQ(m17s_check(&s), 0);
}

static void test_retention(void)
{
    static const m17s_cat_t cats[] = { { M17M_T_MSG, 3000 }, { M17M_T_LOC, 600 }, { 0, 0 } };
    setup(8, cats);
    m17m_msg_t fav = mk("4X1FAV", "keep me", M17M_F_FAVORITE, 0);
    CHECK_EQ(m17m_msg_add(&m, &fav), M17S_OK);
    for (int i = 0; i < 200; i++) {
        char t[64];
        snprintf(t, sizeof(t), "הודעה מספר %d", i);
        m17m_msg_t x = mk("4X1ABC", t, 0, 0);
        CHECK_EQ(m17m_msg_add(&m, &x), M17S_OK);
    }
    CHECK(m.retention_deleted > 100);
    m17m_msg_t g;
    CHECK_EQ(m17m_msg_get(&m, fav.id, &g), M17S_OK);   /* the favorite survived retention */
    CHECK(m17s_cat_live(&s, M17M_T_MSG) <= 3000);
    uint32_t ids[4];
    CHECK_EQ(m17m_msg_list(&m, 0, ids, 1), 1);
    CHECK_EQ(ids[0], 201);
    CHECK_EQ(m17s_check(&s), 0);
}

static void test_settings(void)
{
    setup(8, NULL);
    CHECK_EQ(m17m_get_u8(&m, M17M_G_LANG, 1, 0), 0);   /* default */
    CHECK_EQ(m17m_set_u8(&m, M17M_G_LANG, 1, 2), M17S_OK);
    CHECK_EQ(m17m_set_u8(&m, M17M_G_AUDIO, 3, 7), M17S_OK);
    CHECK_EQ(m17m_set_u8(&m, M17M_G_CODEC, 1, 1), M17S_OK);
    /* never stored: location sharing, transmit permissions, key material */
    CHECK_EQ(m17m_set_u8(&m, M17M_G_LOCATION, M17M_TAG_LOC_SHARING, 1), M17S_ERR_INVAL);
    CHECK_EQ(m17m_set_u8(&m, M17M_G_GENERAL, 0x80, 1), M17S_ERR_INVAL);
    CHECK_EQ(m17m_set_u8(&m, M17M_G_GENERAL, 0x95, 1), M17S_ERR_INVAL);
    /* a hand-made record holding them is ignored, and dropped on the next rewrite; an unknown tag is kept */
    uint8_t rec[] = { M17M_TAG_LOC_SHARING, 1, 1, 0x80, 1, 1, 0x40, 2, 0xAA, 0xBB, M17M_TAG_LOC_HISTORY, 1, 0 };
    CHECK_EQ(m17s_put(&s, M17M_T_SET, M17M_G_LOCATION, 1, rec, sizeof(rec)), M17S_OK);
    reboot();
    CHECK(!m.loc_sharing);
    m17m_loc_sharing(&m, true);
    CHECK_EQ(m17m_get_u8(&m, M17M_G_LOCATION, M17M_TAG_LOC_SHARING, 0), 0);
    CHECK_EQ(m17m_get_u8(&m, M17M_G_LOCATION, 0x80, 0), 0);
    CHECK_EQ(m17m_get_u8(&m, M17M_G_LANG, 1, 0), 2);
    CHECK_EQ(m17m_set_u8(&m, M17M_G_LOCATION, 0x41, 9), M17S_OK);
    uint8_t v[4], l;
    CHECK_EQ(m17m_set_get(&m, M17M_G_LOCATION, 0x40, v, sizeof(v), &l), M17S_OK);   /* unknown tag kept */
    CHECK_EQ(l, 2);
    uint8_t raw[M17M_SET_MAX];
    uint16_t rl;
    CHECK_EQ(m17s_get(&s, M17M_T_SET, M17M_G_LOCATION, raw, sizeof(raw), &rl, NULL), M17S_OK);
    for (uint16_t o = 0; o < rl; o = (uint16_t)(o + 2 + raw[o + 1])) {
        CHECK(raw[o] != M17M_TAG_LOC_SHARING && raw[o] != 0x80);
    }
    reboot();
    CHECK(!m.loc_sharing);   /* sharing is OFF after every restart */
    /* a malformed settings record gives defaults, not half a record */
    uint8_t junk[] = { 1, 5, 2 };
    CHECK_EQ(m17s_put(&s, M17M_T_SET, M17M_G_UI, 1, junk, sizeof(junk)), M17S_OK);
    CHECK_EQ(m17m_get_u8(&m, M17M_G_UI, 1, 42), 42);
}

static void test_location(void)
{
    static const m17s_cat_t cats[] = { { M17M_T_LOC, 40 * 52 }, { 0, 0 } };
    setup(8, cats);
    m17m_fix_t fx = { 320853000, 347818000, 35, 3, M17M_TIME_UNKNOWN, M17M_TQ_UNKNOWN };
    CHECK_EQ(m17m_loc_add(&m, &fx), M17S_ERR_RDONLY);   /* no consent: nothing kept */
    CHECK_EQ(m17m_loc_count(&m), 0);
    CHECK_EQ(m17m_loc_consent(&m, true), M17S_OK);
    for (int i = 0; i < 100; i++) {
        CHECK_EQ(m17m_loc_add(&m, &fx), M17S_OK);
    }
    CHECK(m17m_loc_count(&m) <= (int)(40 * 52 / m17s_rec_size(&s, 16)));
    reboot();
    CHECK(!m.loc_sharing);
    CHECK(m17m_loc_count(&m) > 0);
    CHECK_EQ(m17m_loc_consent(&m, false), M17S_OK);   /* withdrawing consent deletes the history */
    CHECK_EQ(m17m_loc_count(&m), 0);
    reboot();
    CHECK_EQ(m17m_loc_count(&m), 0);
    CHECK_EQ(m17s_check(&s), 0);
}

static void test_others(void)
{
    setup(16, NULL);
    CHECK_EQ(m17m_quick_put(&m, 1, "בדרך הביתה"), M17S_OK);
    CHECK_EQ(m17m_quick_put(&m, 2, "QSL 73"), M17S_OK);
    char t[128], p[16];
    CHECK_EQ(m17m_quick_get(&m, 1, t, sizeof(t)), M17S_OK);
    CHECK(strcmp(t, "בדרך הביתה") == 0);
    CHECK_EQ(m17m_alias_put(&m, "4X1ABC", "דני"), M17S_OK);
    CHECK_EQ(m17m_alias_put(&m, "4z5xyz", "Ruth"), M17S_OK);
    CHECK_EQ(m17m_alias_put(&m, "4X1ABC", "דני בבית"), M17S_OK);
    CHECK_EQ(m17m_alias_find(&m, "4x1abc", t, sizeof(t)), M17S_OK);
    CHECK(strcmp(t, "דני בבית") == 0);
    CHECK_EQ(m17m_draft_put(&m, 1, "4X1ABC", "טיוטה"), M17S_OK);
    CHECK_EQ(m17m_draft_get(&m, 1, p, t, sizeof(t)), M17S_OK);
    CHECK(strcmp(t, "טיוטה") == 0);
    CHECK_EQ(m17m_draft_put(&m, 9, "4X1ABC", "x"), M17S_ERR_INVAL);
    CHECK_EQ(m17m_conv_put(&m, 5, "4X1ABC", 17, 1), M17S_OK);
    uint32_t lr;
    uint8_t fl;
    CHECK_EQ(m17m_conv_get(&m, 5, p, &lr, &fl), M17S_OK);
    CHECK_EQ(lr, 17);
    reboot();
    CHECK_EQ(m17m_alias_find(&m, "4Z5XYZ", t, sizeof(t)), M17S_OK);
    CHECK(strcmp(t, "Ruth") == 0);
    /* voice: 10 s of Codec 2 1600 = 25 frames/s x 8 bytes x 10 s = 2,000 bytes */
    uint32_t vid;
    static uint8_t fr[2000];
    for (unsigned i = 0; i < sizeof(fr); i++) {
        fr[i] = (uint8_t)(i ^ 0x5A);
    }
    CHECK_EQ(m17m_voice_begin(&m, &vid), M17S_OK);
    CHECK_EQ(m17m_voice_append(&m, fr, 1000), M17S_OK);
    CHECK_EQ(m17m_voice_append(&m, fr + 1000, 1000), M17S_OK);
    m17m_voice_t vm = { 1, 10000, M17M_TIME_UNKNOWN, 0, 0, "4X1ABC", 0 };
    CHECK_EQ(m17m_voice_commit(&m, &vm), M17S_OK);
    reboot();
    m17m_voice_t vg;
    uint32_t bytes;
    CHECK_EQ(m17m_voice_get(&m, vid, &vg, &bytes), M17S_OK);
    CHECK_EQ(bytes, 2000);
    CHECK_EQ(vg.duration_ms, 10000);
    static uint8_t back[2000];
    CHECK_EQ(m17s_blob_read(&s, M17M_T_VOICE, vid, 0, back, 2000), M17S_OK);
    CHECK(memcmp(back, fr, 2000) == 0);
    CHECK_EQ(m17s_check(&s), 0);
}

static void test_migration(void)
{
    setup(8, NULL);
    /* three version-0 records (the predecessor layout), one from a future version 9 */
    for (uint32_t id = 1; id <= 3; id++) {
        uint8_t v0[16 + 20];
        memset(v0, 0, sizeof(v0));
        v0[0] = M17M_F_UNREAD;
        memset(v0 + 2, 0xFF, 4);
        memcpy(v0 + 6, "4X1OLD", 6);
        v0[15] = 10;
        memcpy(v0 + 16, "שלום ישן", 10);   /* 15 bytes cut at 10: the last letter is split (invalid UTF-8) */
        CHECK_EQ(m17s_put(&s, M17M_T_MSG, id, 0, v0, 26), M17S_OK);
    }
    uint8_t future[40];
    memset(future, 0x33, sizeof(future));
    CHECK_EQ(m17s_put(&s, M17M_T_MSG, 4, 9, future, sizeof(future)), M17S_OK);
    reboot();
    CHECK_EQ(m.next_id, 5);
    m17m_msg_t g;
    CHECK_EQ(m17m_msg_get(&m, 2, &g), M17S_OK);
    CHECK_EQ(g.stored_ver, 0);
    CHECK(strcmp(g.peer, "4X1OLD") == 0);
    CHECK_EQ(g.time_q, M17M_TQ_UNKNOWN);
    CHECK(g.flags & M17M_F_SANITIZED);
    CHECK(m17m_utf8_valid(g.text, g.text_len));
    CHECK_EQ(m17m_msg_get(&m, 4, &g), M17S_ERR_NEWER);
    CHECK_EQ(m17m_msg_migrate_all(&m), 3);
    CHECK_EQ(m17m_msg_migrate_all(&m), 0);   /* idempotent */
    CHECK_EQ(m17m_msg_get(&m, 2, &g), M17S_OK);
    CHECK_EQ(g.stored_ver, M17M_MSG_VER);
    m17s_info_t in;
    CHECK_EQ(m17s_find(&s, M17M_T_MSG, 4, &in), M17S_OK);   /* the future record is untouched */
    CHECK_EQ(in.ver, 9);
    CHECK_EQ(m17s_check(&s), 0);
}

int main(void)
{
    test_utf8();
    test_messages();
    test_held_rounds();
    test_retention();
    test_settings();
    test_location();
    test_others();
    test_migration();
    m17s_sim_free(&f);
    T_DONE("test_m17s_model");
}
