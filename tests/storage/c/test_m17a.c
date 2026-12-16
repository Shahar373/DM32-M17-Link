/* SPDX-License-Identifier: MIT */
/* The application storage contract m17a@1.0 on synthetic flash (SIMULATION, Phase 18B.3). */
#include "m17a.h"
#include "m17s.h"
#include "m17s_model.h"
#include "m17s_sim.h"
#include "t_common.h"

static m17s_sim_t f;
static m17s_dev_t d;
static m17s_t s;
static m17a_t a;
static m17s_cfg_t c;
static m17s_cat_t cats[8];

static void setup(uint32_t sectors)
{
    m17s_sim_free(&f);
    m17s_sim_init(&f, 4096, sectors, 256, 4, 5);
    m17s_sim_dev(&f, &d);
    memset(&c, 0, sizeof(c));
    c.work = t_work;
    c.work_size = sizeof(t_work);
    m17a_default_cats(sectors * 4096u, cats, 8);
    c.cats = cats;
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    CHECK_EQ(m17a_open(&a, &s), M17S_OK);
}

static void reboot(void)
{
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    CHECK_EQ(m17a_open(&a, &s), M17S_OK);
}

static const m17a_time_t T0 = { 851000000u, M17M_TQ_GPS };

static void test_stamp_and_open_writes_nothing(void)
{
    setup(16);
    uint64_t progs = f.progs;
    m17a_report_t r;
    CHECK_EQ(m17a_recover(&a, &r), M17S_OK);
    CHECK_EQ(f.progs, progs);                 /* open + recover on an empty store write nothing */
    CHECK_EQ(r.stored_major, 0);
    CHECK_EQ(r.actions_resumed, 0);
    CHECK(!r.loc_sharing);
    uint32_t id;
    CHECK_EQ(m17a_msg_rx(&a, "4x1abc", (const uint8_t *)"hi", 2, M17A_ENC_UTF8, T0, &id), M17S_OK);
    reboot();
    CHECK_EQ(m17a_recover(&a, &r), M17S_OK);
    CHECK_EQ(r.stored_major, M17A_VER_MAJOR);
    CHECK_EQ(r.stored_minor, M17A_VER_MINOR);
    CHECK_EQ(r.messages, 1);
    CHECK_EQ(r.conversations, 1);
}

static void test_newer_contract_read_only(void)
{
    setup(16);
    uint32_t id;
    CHECK_EQ(m17a_msg_rx(&a, "4X1ABC", (const uint8_t *)"x", 1, M17A_ENC_UTF8, T0, &id), M17S_OK);
    uint8_t b[2] = { M17A_VER_MAJOR + 1u, 0 };
    CHECK_EQ(m17s_put(&s, M17M_T_META, M17A_META_STAMP, 1, b, 2), M17S_OK);
    reboot();
    m17a_report_t r;
    CHECK_EQ(m17a_recover(&a, &r), M17S_OK);
    CHECK(r.read_only);
    m17m_msg_t m;
    CHECK_EQ(m17a_msg_get(&a, id, &m), M17S_OK);   /* still readable */
    uint64_t progs = f.progs;
    CHECK_EQ(m17a_msg_rx(&a, "4X1ABC", (const uint8_t *)"y", 1, M17A_ENC_UTF8, T0, &id), M17S_ERR_RDONLY);
    CHECK_EQ(m17a_msg_favorite(&a, id, true), M17S_ERR_RDONLY);
    CHECK_EQ(f.progs, progs);
}

static void test_safety_rules(void)
{
    setup(16);
    /* S1 */
    m17m_loc_sharing(&a.m, true);
    CHECK(a.m.loc_sharing);
    reboot();
    CHECK(!a.m.loc_sharing);
    /* S2: transmit authorization and key tags refused, and ignored if found */
    CHECK_EQ(m17m_set_u8(&a.m, M17M_G_GENERAL, 0x80, 1), M17S_ERR_INVAL);
    CHECK_EQ(m17m_set_u8(&a.m, M17M_G_GENERAL, 0x9F, 1), M17S_ERR_INVAL);
    CHECK_EQ(m17m_set_u8(&a.m, M17M_G_LOCATION, M17M_TAG_LOC_SHARING, 1), M17S_ERR_INVAL);
    uint8_t forged[] = { 0x80, 1, 1, 0x05, 1, 7 };
    CHECK_EQ(m17s_put(&s, M17M_T_SET, M17M_G_GENERAL, 1, forged, sizeof(forged)), M17S_OK);
    CHECK_EQ(m17m_get_u8(&a.m, M17M_G_GENERAL, 0x80, 0), 0);
    CHECK_EQ(m17m_get_u8(&a.m, M17M_G_GENERAL, 0x05, 0), 7);
    /* S3: PENDING becomes HELD after restart; nothing can turn it back to PENDING */
    uint32_t out;
    CHECK_EQ(m17a_msg_tx(&a, "4X1ABC", "on my way", T0, &out), M17S_OK);
    m17m_msg_t m;
    CHECK_EQ(m17a_msg_get(&a, out, &m), M17S_OK);
    CHECK_EQ(m.state, M17M_ST_PENDING);
    reboot();
    CHECK_EQ(m17a_msg_get(&a, out, &m), M17S_OK);
    CHECK_EQ(m.state, M17M_ST_HELD);
    CHECK_EQ(m17a_msg_state(&a, out, M17M_ST_PENDING), M17S_ERR_INVAL);
    CHECK_EQ(m17a_msg_state(&a, out, M17M_ST_HELD), M17S_ERR_INVAL);
    m17a_report_t r;
    CHECK_EQ(m17a_recover(&a, &r), M17S_OK);
    CHECK_EQ(r.held, 1);
    CHECK_EQ(r.actions_resumed, 0);
    /* the user's new action: a new message, the old one stays HELD */
    uint32_t again;
    CHECK_EQ(m17a_msg_tx(&a, "4X1ABC", "on my way", T0, &again), M17S_OK);
    CHECK(again > out);
    CHECK_EQ(m17a_msg_get(&a, out, &m), M17S_OK);
    CHECK_EQ(m.state, M17M_ST_HELD);
    /* S3: voice clip flags outside the contract are dropped */
    uint32_t vid;
    CHECK_EQ(m17a_voice_begin(&a, &vid), M17S_OK);
    uint8_t fr[8] = { 1, 2, 3, 4, 5, 6, 7, 8 };
    CHECK_EQ(m17a_voice_append(&a, fr, 8), M17S_OK);
    CHECK_EQ(m17a_voice_commit(&a, M17A_CODEC_1600, 40, T0, "4X1ABC", 0x80 | M17A_VF_LOCAL, 0), M17S_OK);
    m17m_voice_t v;
    uint32_t bytes;
    CHECK_EQ(m17a_voice_get(&a, vid, &v, &bytes), M17S_OK);
    CHECK_EQ(v.flags, M17A_VF_LOCAL);
    CHECK_EQ(a.flags_dropped, 1);
    /* S4: unknown time is explicit; a half-known time is refused */
    uint32_t id;
    CHECK_EQ(m17a_msg_rx(&a, "4X1ABC", (const uint8_t *)"t", 1, M17A_ENC_UTF8, M17A_TIME_UNKNOWN, &id), M17S_OK);
    CHECK_EQ(m17a_msg_get(&a, id, &m), M17S_OK);
    CHECK_EQ(m.time, M17M_TIME_UNKNOWN);
    CHECK_EQ(m.time_q, M17M_TQ_UNKNOWN);
    m17a_time_t bad = { 0, M17M_TQ_UNKNOWN };
    CHECK_EQ(m17a_msg_rx(&a, "4X1ABC", (const uint8_t *)"t", 1, M17A_ENC_UTF8, bad, &id), M17S_ERR_INVAL);
    m17a_time_t bad2 = { M17M_TIME_UNKNOWN, M17M_TQ_GPS };
    CHECK_EQ(m17a_msg_tx(&a, "4X1ABC", "t", bad2, &id), M17S_ERR_INVAL);
}

static void test_text_encodings(void)
{
    setup(16);
    /* Hebrew, mixed direction, digits, emoji (4-byte), combining mark: stored byte for byte, no RAW record */
    const char *mixed = "שלום 4X1ABC, ניפגש ב-10:30 ליד QTH \xF0\x9F\x93\xA1 \xD7\xA9\xD6\xB8 (73)";
    uint32_t id;
    uint64_t progs;
    CHECK_EQ(m17a_msg_rx(&a, "4x1abc", (const uint8_t *)mixed, (uint16_t)strlen(mixed), M17A_ENC_UTF8, T0, &id),
             M17S_OK);
    m17s_info_t in;
    CHECK_EQ(m17s_find(&s, M17A_T_RAW, id, &in), M17S_ERR_NOENT);
    m17m_msg_t m;
    CHECK_EQ(m17a_msg_get(&a, id, &m), M17S_OK);
    CHECK_EQ(m.text_len, strlen(mixed));
    CHECK(memcmp(m.text, mixed, m.text_len) == 0);
    CHECK_EQ(m.flags & (M17M_F_SANITIZED | M17M_F_CUT), 0);
    /* invalid UTF-8: shown sanitized, the original bytes kept */
    const uint8_t badu[] = { 'o', 'k', 0xD7, 0x20, 0xC0, 0xAF, 0xED, 0xA0, 0x80, '!' };
    CHECK_EQ(m17a_msg_rx(&a, "4X1ABC", badu, sizeof(badu), M17A_ENC_M17_SMS, T0, &id), M17S_OK);
    CHECK_EQ(m17a_msg_get(&a, id, &m), M17S_OK);
    CHECK(m.flags & M17M_F_SANITIZED);
    CHECK(m17m_utf8_valid(m.text, m.text_len));
    uint8_t enc, raw[300];
    uint16_t rl;
    CHECK_EQ(m17a_msg_raw(&a, id, &enc, raw, sizeof(raw), &rl), M17S_OK);
    CHECK_EQ(enc, M17A_ENC_M17_SMS);
    CHECK_EQ(rl, sizeof(badu));
    CHECK(memcmp(raw, badu, rl) == 0);
    /* legacy ISO-8859-8 Hebrew (shin, lamed, vav, mem final): ASCII part shown, every byte kept */
    const uint8_t iso[] = { 0xF9, 0xEC, 0xE5, 0xED, ' ', '7', '3' };
    CHECK_EQ(m17a_msg_rx(&a, "4X1ABC", iso, sizeof(iso), M17A_ENC_ISO8859_8, T0, &id), M17S_OK);
    CHECK_EQ(m17a_msg_raw(&a, id, &enc, raw, sizeof(raw), &rl), M17S_OK);
    CHECK_EQ(enc, M17A_ENC_ISO8859_8);
    CHECK(rl == sizeof(iso) && memcmp(raw, iso, rl) == 0);
    /* a 255-byte Hebrew text whose last letter would be split: the cut never splits it, original kept whole */
    uint8_t lng[255];
    for (int i = 0; i < 254; i += 2) {
        lng[i] = 0xD7;
        lng[i + 1] = 0x90;
    }
    lng[254] = 0xD7;   /* a half letter at the end */
    CHECK_EQ(m17a_msg_rx(&a, "4X1ABC", lng, 255, M17A_ENC_UTF8, T0, &id), M17S_OK);
    CHECK_EQ(m17a_msg_get(&a, id, &m), M17S_OK);
    CHECK(m17m_utf8_valid(m.text, m.text_len));
    CHECK_EQ(m17a_msg_raw(&a, id, &enc, raw, sizeof(raw), &rl), M17S_OK);
    CHECK_EQ(rl, 255);
    /* deleting a message deletes its original; a RAW without a message is cleaned by recover */
    CHECK_EQ(m17a_msg_del(&a, id), M17S_OK);
    CHECK_EQ(m17s_find(&s, M17A_T_RAW, id, &in), M17S_ERR_NOENT);
    uint8_t orphan[3] = { M17A_ENC_UNKNOWN, 1, 2 };
    CHECK_EQ(m17s_put(&s, M17A_T_RAW, 999, 1, orphan, 3), M17S_OK);
    reboot();
    m17a_report_t r;
    progs = f.progs;
    CHECK_EQ(m17a_recover(&a, &r), M17S_OK);
    CHECK(f.progs > progs);
    CHECK_EQ(m17s_find(&s, M17A_T_RAW, 999, &in), M17S_ERR_NOENT);
}

static void test_conversations(void)
{
    setup(32);
    uint32_t id, c1, c2, c3;
    CHECK_EQ(m17a_msg_rx(&a, "4X1AAA", (const uint8_t *)"a1", 2, M17A_ENC_UTF8, T0, &id), M17S_OK);
    CHECK_EQ(m17a_msg_rx(&a, "4X1BBB", (const uint8_t *)"b1", 2, M17A_ENC_UTF8, T0, &id), M17S_OK);
    CHECK_EQ(m17a_msg_rx(&a, "4X1CCC", (const uint8_t *)"c1", 2, M17A_ENC_UTF8, T0, &id), M17S_OK);
    CHECK_EQ(m17a_msg_rx(&a, "4x1aaa", (const uint8_t *)"a2", 2, M17A_ENC_UTF8, T0, &id), M17S_OK);
    CHECK_EQ(m17a_conv_for_peer(&a, "4X1AAA", false, &c1), M17S_OK);
    CHECK_EQ(m17a_conv_for_peer(&a, "4X1BBB", false, &c2), M17S_OK);
    CHECK_EQ(m17a_conv_for_peer(&a, "4X1CCC", false, &c3), M17S_OK);
    CHECK_EQ(m17a_conv_for_peer(&a, "4X1ZZZ", false, &id), M17S_ERR_NOENT);
    uint32_t list[8];
    CHECK_EQ(m17a_conv_list(&a, list, 8), 3);
    CHECK_EQ(list[0], c1);   /* newest activity */
    CHECK_EQ(list[1], c3);
    CHECK_EQ(list[2], c2);
    CHECK_EQ(m17a_conv_set_flags(&a, c2, M17A_CF_FAVORITE, 0), M17S_OK);
    uint64_t progs = f.progs;
    CHECK_EQ(m17a_conv_set_flags(&a, c2, M17A_CF_FAVORITE, 0), M17S_OK);
    CHECK_EQ(f.progs, progs);   /* no change, no write */
    CHECK_EQ(m17a_conv_set_flags(&a, c2, 0x40, 0), M17S_ERR_INVAL);
    reboot();
    CHECK_EQ(m17a_conv_list(&a, list, 8), 3);
    CHECK_EQ(list[0], c2);   /* favorite first */
    CHECK_EQ(list[1], c1);
    uint32_t unread, last;
    uint8_t fl;
    char peer[12];
    CHECK_EQ(m17a_conv_get(&a, c1, peer, &fl, &unread, &last), M17S_OK);
    CHECK(strcmp(peer, "4X1AAA") == 0);
    CHECK_EQ(unread, 2);
    CHECK_EQ(m17a_conv_mark_read(&a, c1), M17S_OK);
    CHECK_EQ(m17a_conv_get(&a, c1, NULL, NULL, &unread, NULL), M17S_OK);
    CHECK_EQ(unread, 0);
    uint32_t msgs[8];
    CHECK_EQ(m17a_conv_msgs(&a, c1, 0, msgs, 8), 2);
    CHECK(msgs[0] > msgs[1]);
    CHECK_EQ(m17a_msg_mark_unread(&a, msgs[1]), M17S_OK);
    CHECK_EQ(m17a_conv_get(&a, c1, NULL, NULL, &unread, NULL), M17S_OK);
    CHECK_EQ(unread, 1);
    CHECK_EQ(m17a_conv_msgs(&a, c1, msgs[0], msgs, 8), 1);   /* paging */
    /* drafts: one per conversation */
    CHECK_EQ(m17a_draft_put(&a, c1, "טיוטה ל-AAA"), M17S_OK);
    CHECK_EQ(m17a_draft_put(&a, c3, "draft C"), M17S_OK);
    CHECK_EQ(m17a_draft_put(&a, c1, "טיוטה 2"), M17S_OK);
    reboot();
    char txt[300];
    CHECK_EQ(m17a_draft_get(&a, c1, txt, sizeof(txt)), M17S_OK);
    CHECK(strcmp(txt, "טיוטה 2") == 0);
    CHECK_EQ(m17a_draft_get(&a, c2, txt, sizeof(txt)), M17S_ERR_NOENT);
    /* delete a conversation: messages, draft, record */
    CHECK_EQ(m17a_conv_del(&a, c1), M17S_OK);
    CHECK_EQ(m17a_conv_list(&a, list, 8), 2);
    CHECK_EQ(m17a_draft_get(&a, c1, txt, sizeof(txt)), M17S_ERR_NOENT);
    CHECK_EQ(m17a_draft_get(&a, c3, txt, sizeof(txt)), M17S_OK);
    CHECK_EQ(m17m_msg_count(&a.m), 2);
    reboot();
    CHECK_EQ(m17m_msg_count(&a.m), 2);
    CHECK_EQ(m17s_check(&s), 0);
    /* a new message from the deleted station opens a new conversation with a new id */
    CHECK_EQ(m17a_msg_rx(&a, "4X1AAA", (const uint8_t *)"back", 4, M17A_ENC_UTF8, T0, &id), M17S_OK);
    uint32_t c1b;
    CHECK_EQ(m17a_conv_for_peer(&a, "4X1AAA", false, &c1b), M17S_OK);
    CHECK(c1b != c2 && c1b != c3);
    /* the draft limit is reported, not silently dropped */
    uint32_t cv[M17M_DRAFTS + 1];
    char call[10];
    int okc = 0, quota = 0;
    for (unsigned i = 0; i < M17M_DRAFTS + 1u; i++) {
        snprintf(call, sizeof(call), "4Z%uAB", i);
        CHECK_EQ(m17a_conv_for_peer(&a, call, true, &cv[i]), M17S_OK);
        int r = m17a_draft_put(&a, cv[i], "x");
        okc += r == M17S_OK;
        quota += r == M17S_ERR_QUOTA;
    }
    CHECK_EQ(okc, (int)M17M_DRAFTS - 1);   /* c3 already holds one */
    CHECK_EQ(quota, 2);
}

static void test_prefs(void)
{
    setup(16);
    m17a_prefs_t p, q;
    CHECK_EQ(m17a_prefs_load(&a, &p), M17S_OK);
    CHECK_EQ(p.language, 0);
    CHECK_EQ(p.brightness, 80);
    CHECK_EQ(p.rec_codec, M17A_CODEC_1600);
    uint64_t progs = f.progs;
    CHECK_EQ(m17a_prefs_save(&a, &p), M17S_OK);
    CHECK_EQ(f.progs, progs);   /* defaults need no record */
    p.language = 1;
    p.text_dir = 2;
    p.volume = 12;
    p.voice_codec = M17A_CODEC_1600;
    p.rec_max_s = 60;
    CHECK_EQ(m17a_prefs_save(&a, &p), M17S_OK);
    q = p;
    q.brightness = 5;
    CHECK_EQ(m17a_prefs_save(&a, &q), M17S_ERR_INVAL);
    reboot();
    CHECK_EQ(m17a_prefs_load(&a, &q), M17S_OK);
    CHECK(memcmp(&p, &q, sizeof(p)) == 0);
    /* a stored out-of-range value reads as the default and is counted */
    CHECK_EQ(m17m_set_u8(&a.m, M17M_G_AUDIO, 1, 99), M17S_OK);
    CHECK_EQ(m17a_prefs_load(&a, &q), M17S_OK);
    CHECK_EQ(q.volume, 8);
    CHECK_EQ(a.prefs_invalid, 1);
    /* unknown tags of a newer firmware survive a save */
    CHECK_EQ(m17m_set_u8(&a.m, M17M_G_UI, 0x40, 0x5A), M17S_OK);
    p.font_size = 2;
    CHECK_EQ(m17a_prefs_save(&a, &p), M17S_OK);
    CHECK_EQ(m17m_get_u8(&a.m, M17M_G_UI, 0x40, 0), 0x5A);
}

static void test_voice(void)
{
    setup(64);
    uint8_t fr[400];
    for (unsigned i = 0; i < sizeof(fr); i++) {
        fr[i] = (uint8_t)(i * 7u + 3u);
    }
    uint32_t ids[16], vid[6];
    for (int k = 0; k < 6; k++) {
        CHECK_EQ(m17a_voice_begin(&a, &vid[k]), M17S_OK);
        for (int sec = 0; sec < 5; sec++) {
            CHECK_EQ(m17a_voice_append(&a, fr, 200), M17S_OK);
        }
        CHECK_EQ(m17a_voice_commit(&a, M17A_CODEC_1600, 5000, T0, NULL, M17A_VF_LOCAL | M17A_VF_UNHEARD, 0),
                 M17S_OK);
    }
    CHECK_EQ(m17a_voice_list(&a, ids, 16), 6);
    CHECK_EQ(ids[0], vid[5]);
    uint8_t rb[200];
    CHECK_EQ(m17a_voice_read(&a, vid[2], 600, rb, 200), M17S_OK);
    CHECK(memcmp(rb, fr, 200) == 0);
    /* cancel: nothing listed, nothing after a restart */
    uint32_t cx;
    CHECK_EQ(m17a_voice_begin(&a, &cx), M17S_OK);
    CHECK_EQ(m17a_voice_append(&a, fr, 200), M17S_OK);
    CHECK_EQ(m17a_voice_cancel(&a), M17S_OK);
    CHECK_EQ(m17a_voice_list(&a, ids, 16), 6);
    /* an interrupted recording (no commit) vanishes at the next mount */
    CHECK_EQ(m17a_voice_begin(&a, &cx), M17S_OK);
    CHECK_EQ(m17a_voice_append(&a, fr, 400), M17S_OK);
    reboot();
    CHECK_EQ(m17a_voice_list(&a, ids, 16), 6);
    CHECK_EQ(s.st.orphans_dropped > 0, 1);
    /* the id floor: deleting the newest clip never hands its id out again */
    CHECK_EQ(m17a_voice_del(&a, vid[5]), M17S_OK);
    reboot();
    uint32_t nid;
    CHECK_EQ(m17a_voice_begin(&a, &nid), M17S_OK);
    CHECK(nid > vid[5]);
    CHECK_EQ(m17a_voice_append(&a, fr, 8), M17S_OK);
    CHECK_EQ(m17a_voice_commit(&a, M17A_CODEC_3200, 20, M17A_TIME_UNKNOWN, NULL, 0, 0), M17S_OK);
    /* favorites survive retention; make_room deletes the oldest other clips */
    CHECK_EQ(m17a_voice_set_flags(&a, vid[0], M17A_VF_FAVORITE, M17A_VF_UNHEARD), M17S_OK);
    m17m_voice_t v;
    uint32_t bytes;
    CHECK_EQ(m17a_voice_get(&a, vid[0], &v, &bytes), M17S_OK);
    CHECK_EQ(v.flags, M17A_VF_FAVORITE | M17A_VF_LOCAL);
    CHECK_EQ(bytes, 1000);
    CHECK_EQ(m17a_voice_read(&a, vid[0], 0, rb, 200), M17S_OK);   /* chunks kept by the meta rewrite */
    CHECK(memcmp(rb, fr, 200) == 0);
    /* a plain put over a blob's meta would orphan its chunks: refused (Phase 18B fix) */
    uint8_t junk[4] = { 0 };
    CHECK_EQ(m17s_put(&s, M17M_T_VOICE, vid[0], 1, junk, 4), M17S_ERR_EXIST);
    CHECK_EQ(m17a_voice_read(&a, vid[0], 0, rb, 200), M17S_OK);
    reboot();
    CHECK_EQ(m17a_voice_read(&a, vid[0], 0, rb, 200), M17S_OK);
    CHECK_EQ(m17a_voice_get(&a, vid[0], &v, &bytes), M17S_OK);
    CHECK_EQ(v.flags, M17A_VF_FAVORITE | M17A_VF_LOCAL);
    uint32_t live = m17s_cat_live(&s, M17M_T_VOICE);
    CHECK_EQ(m17a_voice_make_room(&a, 3000, live), M17S_OK);
    CHECK_EQ(m17a_voice_get(&a, vid[0], &v, &bytes), M17S_OK);
    CHECK_EQ(m17a_voice_get(&a, vid[1], &v, &bytes), M17S_ERR_NOENT);
    CHECK(m17s_cat_live(&s, M17M_T_VOICE) + 3000u <= live);
    CHECK_EQ(m17a_voice_make_room(&a, 1u << 30, live), M17S_ERR_QUOTA);   /* only the favorite is left */
    CHECK_EQ(m17a_voice_get(&a, vid[0], &v, &bytes), M17S_OK);
    CHECK_EQ(m17s_check(&s), 0);
}

/* A forged or exhausted id floor must not wrap ids to 0: that would make every earlier PENDING message current (S3) */
static void test_id_space_exhausted(void)
{
    setup(16);
    uint32_t out, in;
    CHECK_EQ(m17a_msg_tx(&a, "4X1ABC", "before", T0, &out), M17S_OK);
    /* a forged PENDING message with the highest possible id, from an earlier session */
    uint8_t b[64];
    m17m_msg_t fm;
    memset(&fm, 0, sizeof(fm));
    fm.flags = M17M_F_OUT;
    fm.state = M17M_ST_PENDING;
    strcpy(fm.peer, "4X1ABC");
    fm.text_len = 1;
    fm.text[0] = 'x';
    int n = m17m_msg_encode(&fm, b, sizeof(b));
    CHECK(n > 0);
    CHECK_EQ(m17s_put(&s, M17M_T_MSG, 0xFFFFFFFFu, M17M_MSG_VER, b, (uint16_t)n), M17S_OK);
    uint8_t fl[4] = { 0xFF, 0xFF, 0xFF, 0xFF };
    CHECK_EQ(m17s_put(&s, M17M_T_META, 1, 1, fl, 4), M17S_OK);
    reboot();
    CHECK(a.m.next_id > M17M_ID_LAST);
    CHECK(a.m.session_first > M17M_ID_LAST);
    m17m_msg_t m;
    CHECK_EQ(m17a_msg_get(&a, out, &m), M17S_OK);
    CHECK_EQ(m.state, M17M_ST_HELD);
    CHECK_EQ(m17a_msg_get(&a, 0xFFFFFFFFu, &m), M17S_OK);
    CHECK_EQ(m.state, M17M_ST_HELD);
    CHECK_EQ(m17m_held_count(&a.m), 2);
    uint32_t live = s.live_total;
    CHECK_EQ(m17a_msg_tx(&a, "4X1ABC", "after", T0, &in), M17S_ERR_FULL);
    CHECK_EQ(m17a_msg_rx(&a, "4X1ABC", (const uint8_t *)"\xE9", 1, M17A_ENC_ISO8859_8, T0, &in), M17S_ERR_FULL);
    CHECK_EQ(s.live_total, live);   /* nothing written, not even the original bytes */
    CHECK(m17s_check(&s) == 0);
    /* a forged voice id floor saturates: recording is refused, never handed id 0 */
    CHECK_EQ(m17s_put(&s, M17M_T_META, M17A_META_VOICE_FLOOR, 1, fl, 4), M17S_OK);
    reboot();
    uint32_t vid = 0;
    CHECK(m17a_voice_begin(&a, &vid) != M17S_OK);
    CHECK_EQ(vid, 0);
}

/* A deleted conversation's id never comes back, even when it was the newest, and across a restart */
static void test_conv_ids_not_reused(void)
{
    setup(16);
    uint32_t c1, c2, c3, c4, id;
    CHECK_EQ(m17a_conv_for_peer(&a, "4X1ABC", true, &c1), M17S_OK);
    CHECK_EQ(m17a_conv_for_peer(&a, "4Z5XYZ", true, &c2), M17S_OK);
    CHECK_EQ(m17a_msg_rx(&a, "4Z5XYZ", (const uint8_t *)"hi", 2, M17A_ENC_UTF8, T0, &id), M17S_OK);
    CHECK_EQ(m17a_conv_del(&a, c2), M17S_OK);
    CHECK_EQ(m17a_conv_for_peer(&a, "OH2CCC", true, &c3), M17S_OK);
    CHECK(c3 > c2);
    CHECK_EQ(m17a_conv_del(&a, c3), M17S_OK);
    reboot();
    CHECK_EQ(m17a_conv_for_peer(&a, "4Z5XYZ", true, &c4), M17S_OK);
    CHECK(c4 > c3);
    CHECK(c1 < c2);
    uint32_t ids[8];
    CHECK_EQ(m17a_conv_msgs(&a, c4, 0, ids, 8), 0);   /* the old conversation's messages did not come back */
    CHECK(m17s_check(&s) == 0);
}

int main(void)
{
    test_stamp_and_open_writes_nothing();
    test_newer_contract_read_only();
    test_safety_rules();
    test_text_encodings();
    test_conversations();
    test_prefs();
    test_voice();
    test_id_space_exhausted();
    test_conv_ids_not_reused();
    m17s_sim_free(&f);
    T_DONE("test_m17a");
}
