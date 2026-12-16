/* SPDX-License-Identifier: MIT */
/*
 * Messenger persistence simulator (Phase 18B.4). SIMULATION ONLY: synthetic NOR flash in RAM, no radio, no serial
 * port, no RF. Nothing is transmitted: the "radio" below is a counter that records what the application asked to send.
 *
 * Part A: the application storage contract m17a@1.0 over M17P, the 14 steps of docs/phase18b/MESSENGER_INTEGRATION.md,
 *         with a power-cut sweep over every program and erase of ten application operations.
 * Part B: the Phase 19A firmware messenger (firmware/apps/m17l_msgr.c, m17l_conv.c, compiled read-only) persisted
 *         through its own interface m17l_conv_store_t, served by M17P (m17p_conv_store.c), with a power-cut sweep.
 *
 *   msgr_sim [--kib N] [--seed S] [--json FILE] [--quick] [--quiet]
 * Exit status 0 when every check passed.
 */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "m17a.h"
#include "m17l_conv.h"
#include "m17l_msgr.h"
#include "m17p_conv_store.h"
#include "m17s.h"
#include "m17s_model.h"
#include "m17s_sim.h"

/* ------------------------------------------------------------------------------------------------------------------ */
static int quiet;
static unsigned checks_ok, checks_bad;
static FILE *jf;

static void say(const char *fmt, ...)
{
    if (quiet) {
        return;
    }
    va_list ap;
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
}

#define EXPECT(cond, ...)                                                                                              \
    do {                                                                                                               \
        if (cond) {                                                                                                    \
            checks_ok++;                                                                                               \
        } else {                                                                                                       \
            checks_bad++;                                                                                              \
            step_ok = 0;                                                                                               \
            fprintf(stderr, "  FAIL %s:%d: %s: ", __FILE__, __LINE__, #cond);                                          \
            fprintf(stderr, __VA_ARGS__);                                                                              \
            fprintf(stderr, "\n");                                                                                     \
        }                                                                                                              \
    } while (0)

static int step_ok;
static int json_first_step = 1;
static char step_detail[512];

static void step_begin(int n, const char *name)
{
    step_ok = 1;
    step_detail[0] = 0;
    say("\n[%2d] %s\n", n, name);
}

static void detail(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    char line[256];
    vsnprintf(line, sizeof(line), fmt, ap);
    va_end(ap);
    say("     %s\n", line);
    size_t l = strlen(step_detail);
    if (l + strlen(line) + 3 < sizeof(step_detail)) {
        snprintf(step_detail + l, sizeof(step_detail) - l, "%s%s", l ? "; " : "", line);
    }
}

static void json_str(const char *s)
{
    fputc('"', jf);
    for (; *s; s++) {
        if (*s == '"' || *s == '\\') {
            fputc('\\', jf);
        }
        if ((unsigned char)*s < 0x20) {
            fputc(' ', jf);
            continue;
        }
        fputc(*s, jf);
    }
    fputc('"', jf);
}

static void step_end(const char *part, int n, const char *name)
{
    say("     -> %s\n", step_ok ? "PASS" : "FAIL");
    if (jf) {
        fprintf(jf, "%s\n    {\"part\": \"%s\", \"step\": %d, \"name\": ", json_first_step ? "" : ",", part, n);
        json_str(name);
        fprintf(jf, ", \"ok\": %s, \"detail\": ", step_ok ? "true" : "false");
        json_str(step_detail);
        fprintf(jf, "}");
        json_first_step = 0;
    }
}

/* ---- synthetic flash and snapshots -------------------------------------------------------------------------------- */
static m17s_sim_t f;
static m17s_dev_t d;
static m17s_t s;
static m17s_cfg_t cfg;
static m17s_cat_t cats[8];
static uint64_t work[512];   /* 4 KiB, 8-byte aligned without compiler extensions */
static m17a_t a;
static m17a_report_t rep;

typedef struct {
    uint8_t *mem;
    uint32_t *ec;
    uint16_t *pp;
    size_t nmem, nsec, npg;
} snap_t;

static void snap_save(snap_t *sn)
{
    sn->nmem = (size_t)f.sector_size * f.sector_count;
    sn->nsec = f.sector_count;
    sn->npg = sn->nmem / f.page_size;
    if (!sn->mem) {
        sn->mem = malloc(sn->nmem);
        sn->ec = malloc(sn->nsec * sizeof(uint32_t));
        sn->pp = malloc(sn->npg * sizeof(uint16_t));
    }
    memcpy(sn->mem, f.mem, sn->nmem);
    memcpy(sn->ec, f.erase_count, sn->nsec * sizeof(uint32_t));
    memcpy(sn->pp, f.page_progs, sn->npg * sizeof(uint16_t));
}

static void snap_load(const snap_t *sn)
{
    memcpy(f.mem, sn->mem, sn->nmem);
    memcpy(f.erase_count, sn->ec, sn->nsec * sizeof(uint32_t));
    memcpy(f.page_progs, sn->pp, sn->npg * sizeof(uint16_t));
    f.powered = true;
    f.ops_to_cut = -1;
    f.cut_next_erase = false;
}

static void snap_free(snap_t *sn)
{
    free(sn->mem);
    free(sn->ec);
    free(sn->pp);
    memset(sn, 0, sizeof(*sn));
}

/* A restart: every RAM structure is rebuilt from flash */
static int boot(void)
{
    memset(&s, 0, sizeof(s));
    memset(&a, 0, sizeof(a));
    int r = m17s_mount(&s, &d, &cfg);
    if (r != M17S_OK) {
        return r;
    }
    r = m17a_open(&a, &s);
    if (r != M17S_OK) {
        return r;
    }
    return m17a_recover(&a, &rep);
}

static uint64_t dev_ops(void)
{
    return f.progs + f.erases;
}

/* ---- the application's view, as a digest ---------------------------------------------------------------------------- */
enum { DG_NO_UNREAD = 1, DG_NO_PREFS = 2, DG_HELD_IS_PENDING = 4 };

static uint32_t crc(uint32_t c, const void *p, size_t n)
{
    return m17s_crc32(c, p, n);
}

typedef struct {
    uint32_t all, msgs, convs, drafts, prefs, voice;
    uint32_t n_msgs, n_convs, n_drafts, n_voice;
} dg_t;

static void digest(dg_t *g, int mode, uint32_t skip_conv)
{
    memset(g, 0, sizeof(*g));
    uint32_t ids[32], before = 0;
    for (;;) {
        int n = m17m_msg_list(&a.m, before, ids, 32);
        if (n <= 0) {
            break;
        }
        for (int i = 0; i < n; i++) {
            m17m_msg_t m;
            if (m17a_msg_get(&a, ids[i], &m) != M17S_OK) {
                g->msgs = crc(g->msgs, "?", 1);
                continue;
            }
            if (skip_conv && m.conv == skip_conv) {
                continue;
            }
            uint8_t fl = (uint8_t)(mode & DG_NO_UNREAD ? m.flags & ~M17M_F_UNREAD : m.flags);
            if ((mode & DG_HELD_IS_PENDING) && m.state == M17M_ST_HELD) {
                m.state = M17M_ST_PENDING;   /* the one change a restart makes on purpose (checked in step 10) */
            }
            g->msgs = crc(g->msgs, &m.id, 4);
            g->msgs = crc(g->msgs, &fl, 1);
            g->msgs = crc(g->msgs, &m.state, 1);
            g->msgs = crc(g->msgs, &m.time, 4);
            g->msgs = crc(g->msgs, &m.time_q, 1);
            g->msgs = crc(g->msgs, m.peer, strlen(m.peer));
            g->msgs = crc(g->msgs, &m.conv, 4);
            g->msgs = crc(g->msgs, m.text, m.text_len);
            uint8_t enc, raw[300];
            uint16_t rl = 0;
            if (m17a_msg_raw(&a, m.id, &enc, raw, sizeof(raw), &rl) == M17S_OK) {
                g->msgs = crc(g->msgs, &enc, 1);
                g->msgs = crc(g->msgs, raw, rl);
            }
            g->n_msgs++;
        }
        before = ids[n - 1];
    }
    uint32_t convs[64];
    int nc = m17a_conv_list(&a, convs, 64);
    for (int i = 0; i < nc; i++) {
        if (skip_conv && convs[i] == skip_conv) {
            continue;
        }
        char peer[12] = { 0 };
        uint8_t fl = 0;
        uint32_t unread = 0, last = 0;
        m17a_conv_get(&a, convs[i], peer, &fl, &unread, &last);
        g->convs = crc(g->convs, &convs[i], 4);
        g->convs = crc(g->convs, peer, strlen(peer));
        g->convs = crc(g->convs, &fl, 1);
        if (!(mode & DG_NO_UNREAD)) {
            g->convs = crc(g->convs, &unread, 4);
        }
        char txt[300];
        if (m17a_draft_get(&a, convs[i], txt, sizeof(txt)) == M17S_OK) {
            g->drafts = crc(g->drafts, &convs[i], 4);
            g->drafts = crc(g->drafts, txt, strlen(txt));
            g->n_drafts++;
        }
        g->n_convs++;
    }
    if (!(mode & DG_NO_PREFS)) {
        m17a_prefs_t p;
        m17a_prefs_load(&a, &p);
        g->prefs = crc(0, &p, sizeof(p));
    }
    uint32_t vids[64];
    int nv = m17a_voice_list(&a, vids, 64);
    for (int i = 0; i < nv; i++) {
        m17m_voice_t v;
        uint32_t bytes = 0;
        if (m17a_voice_get(&a, vids[i], &v, &bytes) != M17S_OK) {
            g->voice = crc(g->voice, "?", 1);
            continue;
        }
        g->voice = crc(g->voice, &vids[i], 4);
        g->voice = crc(g->voice, &bytes, 4);
        g->voice = crc(g->voice, &v.flags, 1);
        uint8_t buf[512];
        for (uint32_t o = 0; o < bytes; o += sizeof(buf)) {
            uint32_t k = bytes - o < sizeof(buf) ? bytes - o : (uint32_t)sizeof(buf);
            if (m17a_voice_read(&a, vids[i], o, buf, k) != M17S_OK) {
                g->voice = crc(g->voice, "!", 1);
                break;
            }
            g->voice = crc(g->voice, buf, k);
        }
        g->n_voice++;
    }
    g->all = g->msgs ^ (g->convs * 3u) ^ (g->drafts * 5u) ^ (g->prefs * 7u) ^ (g->voice * 11u);
}

/* ---- the application: a simulated "outbox" loop that would transmit anything PENDING ------------------------------ */
static unsigned radio_tx_requests;   /* what the application asked the (simulated) radio to send */

static void app_outbox_tick(void)
{
    /* The application sends only messages that are PENDING in this session. HELD (from an earlier session) needs a
     * new user action. This is the rule the contract makes checkable: state, not a stored "to do" list. */
    uint32_t ids[32], before = 0;
    for (;;) {
        int n = m17m_msg_list(&a.m, before, ids, 32);
        if (n <= 0) {
            break;
        }
        for (int i = 0; i < n; i++) {
            m17m_msg_t m;
            if (m17a_msg_get(&a, ids[i], &m) == M17S_OK && (m.flags & M17M_F_OUT) && m.state == M17M_ST_PENDING) {
                radio_tx_requests++;
                m17a_msg_state(&a, m.id, M17M_ST_SENT);
            }
        }
        before = ids[n - 1];
    }
}

/* ---- Part A ---------------------------------------------------------------------------------------------------------- */
static const m17a_time_t T_GPS = { 852076800u, M17M_TQ_GPS };   /* 2027-01-01 */
static uint32_t cA, cB, cC, held_id, fav_msg, del1, del2, iso_id, vclip, vclip2;
static const char *HE_DRAFT = "טיוטה: נתראה ב-18:00 ליד ה-QTH, להביא 2 סוללות (73)";
static const char *HE_MIXED = "שלום! the repeater on 438.500 is up, נבדוק ב-RX \xF0\x9F\x93\xBB";

typedef struct {
    uint32_t id;
    uint8_t flags, state;
    uint32_t conv;
} expect_t;

static int part_a(unsigned seed)
{
    int all_ok = 1;
    uint32_t id;
    char txt[320];
    m17m_msg_t m;

    /* 1 */
    step_begin(1, "Create several conversations");
    EXPECT(m17a_conv_for_peer(&a, "4X1AAA", true, &cA) == M17S_OK, "conv A");
    EXPECT(m17a_conv_for_peer(&a, "4z5bbb", true, &cB) == M17S_OK, "conv B");
    EXPECT(m17a_conv_for_peer(&a, "OH2CCC", true, &cC) == M17S_OK, "conv C");
    uint32_t again;
    EXPECT(m17a_conv_for_peer(&a, "4Z5BBB", true, &again) == M17S_OK && again == cB, "same station, same conv");
    detail("conversations %u (4X1AAA), %u (4Z5BBB), %u (OH2CCC); callsigns are case-insensitive", cA, cB, cC);
    step_end("A", 1, "Create several conversations");
    all_ok &= step_ok;

    /* 2 */
    step_begin(2, "Receive synthetic messages");
    const char *texts[] = { "CQ CQ de 4X1AAA", HE_MIXED, "QSL 73", "בדיקה 1 2 3", "ok", "RX report 5/9" };
    const char *peers[] = { "4X1AAA", "4Z5BBB", "4X1AAA", "4Z5BBB", "OH2CCC", "OH2CCC" };
    for (int i = 0; i < 6; i++) {
        m17a_time_t t = (i == 4) ? M17A_TIME_UNKNOWN : (m17a_time_t){ T_GPS.value + (uint32_t)i * 60u, M17M_TQ_GPS };
        EXPECT(m17a_msg_rx(&a, peers[i], (const uint8_t *)texts[i], (uint16_t)strlen(texts[i]), M17A_ENC_UTF8, t, &id) ==
                   M17S_OK,
               "rx %d", i);
        if (i == 0) {
            del1 = id;
        }
        if (i == 2) {
            fav_msg = id;
        }
        if (i == 5) {
            del2 = id;
        }
    }
    const uint8_t badsms[] = { 'h', 'i', ' ', 0xD7, 0xA9, 0xD7, ' ', 0xFF, '!' };
    EXPECT(m17a_msg_rx(&a, "OH2CCC", badsms, sizeof(badsms), M17A_ENC_M17_SMS, T_GPS, &id) == M17S_OK, "bad utf8");
    const uint8_t iso[] = { 0xF9, 0xEC, 0xE5, 0xED, ' ', '7', '3' };
    EXPECT(m17a_msg_rx(&a, "4Z5BBB", iso, sizeof(iso), M17A_ENC_ISO8859_8, T_GPS, &iso_id) == M17S_OK, "iso");
    EXPECT(m17a_msg_tx(&a, "4X1AAA", "73, see you tomorrow", T_GPS, &id) == M17S_OK, "tx");
    EXPECT(m17a_msg_state(&a, id, M17M_ST_SENT) == M17S_OK, "sent");
    EXPECT(m17a_msg_tx(&a, "4Z5BBB", "ההודעה הזאת ממתינה בתור", M17A_TIME_UNKNOWN, &held_id) == M17S_OK,
           "pending at shutdown");
    /* a voice clip recorded locally, attached to conversation B */
    EXPECT(m17a_voice_begin(&a, &vclip) == M17S_OK, "voice");
    uint8_t fr[200];
    for (unsigned i = 0; i < sizeof(fr); i++) {
        fr[i] = (uint8_t)(i * 13u + seed);
    }
    for (int k = 0; k < 10; k++) {
        EXPECT(m17a_voice_append(&a, fr, sizeof(fr)) == M17S_OK, "append");
    }
    EXPECT(m17a_voice_commit(&a, M17A_CODEC_1600, 10000, T_GPS, "4Z5BBB", M17A_VF_LOCAL, 0) == M17S_OK, "commit");
    detail("9 messages (6 UTF-8 incl. Hebrew/emoji, 1 invalid UTF-8 SMS, 1 ISO-8859-8, 2 sent); 1 clip 10 s @1600");
    detail("one message has no known time; one outgoing message is still PENDING");
    step_end("A", 2, "Receive synthetic messages");
    all_ok &= step_ok;

    /* 3 */
    step_begin(3, "Save unread states");
    EXPECT(m17a_conv_mark_read(&a, cA) == M17S_OK, "read A");
    uint32_t ids[16];
    int n = m17a_conv_msgs(&a, cA, 0, ids, 16);
    EXPECT(n >= 2, "A has messages");
    EXPECT(m17a_msg_mark_unread(&a, fav_msg) == M17S_OK, "unread one");
    uint32_t ua, ub, uc;
    m17a_conv_get(&a, cA, NULL, NULL, &ua, NULL);
    m17a_conv_get(&a, cB, NULL, NULL, &ub, NULL);
    m17a_conv_get(&a, cC, NULL, NULL, &uc, NULL);
    EXPECT(ua == 1 && ub == 3 && uc == 3, "unread %u %u %u", ua, ub, uc);
    detail("unread: 4X1AAA %u (one marked unread again), 4Z5BBB %u, OH2CCC %u", ua, ub, uc);
    step_end("A", 3, "Save unread states");
    all_ok &= step_ok;

    /* 4 */
    step_begin(4, "Add favorites");
    EXPECT(m17a_conv_set_flags(&a, cC, M17A_CF_FAVORITE, 0) == M17S_OK, "fav conv");
    EXPECT(m17a_msg_favorite(&a, fav_msg, true) == M17S_OK, "fav msg");
    EXPECT(m17a_voice_set_flags(&a, vclip, M17A_VF_FAVORITE, 0) == M17S_OK, "fav clip");
    detail("favorite conversation OH2CCC, favorite message %u, favorite voice clip %u", fav_msg, vclip);
    step_end("A", 4, "Add favorites");
    all_ok &= step_ok;

    /* 5 */
    step_begin(5, "Create a draft");
    EXPECT(m17a_draft_put(&a, cA, HE_DRAFT) == M17S_OK, "draft");
    m17a_prefs_t p;
    m17a_prefs_load(&a, &p);
    p.language = 1;
    p.text_dir = 0;
    p.rec_codec = M17A_CODEC_1600;
    p.volume = 11;
    EXPECT(m17a_prefs_save(&a, &p) == M17S_OK, "prefs");
    m17m_loc_sharing(&a.m, true);
    detail("Hebrew draft in 4X1AAA (%u UTF-8 bytes); language Hebrew; location sharing switched ON (RAM only)",
           (unsigned)strlen(HE_DRAFT));
    step_end("A", 5, "Create a draft");
    all_ok &= step_ok;

    /* 6 */
    step_begin(6, "Simulate shutdown");
    dg_t before;
    uint32_t list_before[8];
    int nlb = m17a_conv_list(&a, list_before, 8);
    digest(&before, DG_HELD_IS_PENDING, 0);
    /* PENDING reads as HELD after a restart (step 10 checks it): both digests count HELD as PENDING */
    detail("state digest %08X: %u messages, %u conversations, %u drafts, %u clips", before.all, before.n_msgs,
           before.n_convs, before.n_drafts, before.n_voice);
    detail("power removed with no shutdown call (the store has none: every write is final when it returns)");
    memset(&a, 0, sizeof(a));
    memset(&s, 0, sizeof(s));
    step_end("A", 6, "Simulate shutdown");
    all_ok &= step_ok;

    /* 7 */
    step_begin(7, "Restart the simulated application");
    uint64_t t0 = f.reads;
    EXPECT(boot() == M17S_OK, "boot");
    detail("mount + open + recover: %llu flash reads, %u bytes read by mount, est. %.1f ms flash time",
           (unsigned long long)(f.reads - t0), s.st.mount_reads, (double)s.st.mount_reads * 8.0 / 21000.0);
    EXPECT(rep.stored_major == M17A_VER_MAJOR, "stamp");
    step_end("A", 7, "Restart the simulated application");
    all_ok &= step_ok;

    /* 8 */
    step_begin(8, "Recover the conversations and draft");
    dg_t after;
    digest(&after, DG_HELD_IS_PENDING, 0);
    EXPECT(after.n_msgs == before.n_msgs && after.n_convs == before.n_convs && after.n_drafts == before.n_drafts &&
               after.n_voice == before.n_voice,
           "counts");
    EXPECT(after.convs == before.convs, "conversations and unread");
    EXPECT(after.drafts == before.drafts, "draft");
    EXPECT(after.voice == before.voice, "voice");
    EXPECT(after.prefs == before.prefs, "prefs");
    EXPECT(m17a_draft_get(&a, cA, txt, sizeof(txt)) == M17S_OK && strcmp(txt, HE_DRAFT) == 0, "draft text");
    detail("all %u messages, %u conversations, the draft and the clip recovered; draft byte-exact", after.n_msgs,
           after.n_convs);
    step_end("A", 8, "Recover the conversations and draft");
    all_ok &= step_ok;

    /* 9 */
    step_begin(9, "Verify ordering and metadata");
    uint32_t list_after[8];
    int nla = m17a_conv_list(&a, list_after, 8);
    EXPECT(nla == nlb && memcmp(list_after, list_before, (size_t)nla * 4u) == 0, "conversation order");
    EXPECT(list_after[0] == cC, "favorite first");
    uint32_t prev = 0xFFFFFFFFu;
    int ordered = 1;
    n = m17a_conv_msgs(&a, cB, 0, ids, 16);
    for (int i = 0; i < n; i++) {
        ordered &= ids[i] < prev;
        prev = ids[i];
    }
    EXPECT(ordered, "newest first");
    EXPECT(m17a_msg_get(&a, fav_msg, &m) == M17S_OK && (m.flags & M17M_F_FAVORITE) && (m.flags & M17M_F_UNREAD),
           "fav+unread");
    EXPECT(m17a_msg_get(&a, del2 - 1, &m) == M17S_OK && m.time == M17M_TIME_UNKNOWN && m.time_q == M17M_TQ_UNKNOWN,
           "unknown time stays unknown");
    uint8_t enc, raw[300];
    uint16_t rl;
    EXPECT(m17a_msg_raw(&a, iso_id, &enc, raw, sizeof(raw), &rl) == M17S_OK && enc == M17A_ENC_ISO8859_8 && rl == 7 &&
               raw[0] == 0xF9,
           "ISO original");
    int he_ok = 0;
    n = m17a_conv_msgs(&a, cB, 0, ids, 16);
    for (int i = 0; i < n; i++) {
        if (m17a_msg_get(&a, ids[i], &m) == M17S_OK && m.text_len == strlen(HE_MIXED) &&
            memcmp(m.text, HE_MIXED, m.text_len) == 0) {
            he_ok = 1;
        }
    }
    EXPECT(he_ok, "mixed-direction text byte-exact");
    m17a_prefs_t q;
    m17a_prefs_load(&a, &q);
    EXPECT(q.language == 1 && q.volume == 11, "prefs");
    EXPECT(after.msgs == before.msgs, "every message field identical");
    detail("order: favorites first, then newest activity; ids grow; time quality kept; originals kept");
    step_end("A", 9, "Verify ordering and metadata");
    all_ok &= step_ok;

    /* 10 */
    step_begin(10, "Verify no pending external action is executed");
    EXPECT(m17a_msg_get(&a, held_id, &m) == M17S_OK && m.state == M17M_ST_HELD, "HELD");
    EXPECT(rep.held == 1, "held %u", rep.held);
    EXPECT(rep.actions_resumed == 0, "resumed");
    EXPECT(!a.m.loc_sharing && !rep.loc_sharing, "sharing OFF");
    radio_tx_requests = 0;
    for (int tick = 0; tick < 100; tick++) {
        app_outbox_tick();
    }
    EXPECT(radio_tx_requests == 0, "tx requests %u", radio_tx_requests);
    detail("the queued message reads HELD (%u held); 100 outbox ticks asked the radio for %u transmissions", rep.held,
           radio_tx_requests);
    detail("location sharing is OFF after the restart; no transmit authorization is stored (tags 0x80-0x9F refused)");
    EXPECT(m17m_set_u8(&a.m, M17M_G_GENERAL, 0x80, 1) == M17S_ERR_INVAL, "tx auth refused");
    /* only a new user action sends: a new message */
    EXPECT(m17a_msg_tx(&a, "4Z5BBB", "ההודעה הזאת ממתינה בתור", T_GPS, &id) == M17S_OK, "resend as new");
    app_outbox_tick();
    EXPECT(radio_tx_requests == 1, "one send for one new action");
    EXPECT(m17a_msg_get(&a, held_id, &m) == M17S_OK && m.state == M17M_ST_HELD, "old stays HELD");
    detail("after the user's explicit 'send again': exactly 1 request, for the new message %u", id);
    step_end("A", 10, "Verify no pending external action is executed");
    all_ok &= step_ok;

    /* 11 */
    step_begin(11, "Delete selected messages");
    EXPECT(m17a_msg_del(&a, del1) == M17S_OK, "del1");
    EXPECT(m17a_msg_del(&a, del2) == M17S_OK, "del2");
    EXPECT(m17a_msg_del(&a, iso_id) == M17S_OK, "del iso (and its original)");
    EXPECT(m17a_voice_begin(&a, &vclip2) == M17S_OK, "clip2");
    EXPECT(m17a_voice_append(&a, fr, 100) == M17S_OK, "a");
    EXPECT(m17a_voice_commit(&a, M17A_CODEC_3200, 250, T_GPS, NULL, M17A_VF_LOCAL, 0) == M17S_OK, "c");
    EXPECT(m17a_voice_del(&a, vclip2) == M17S_OK, "del clip2");
    m17s_info_t in;
    EXPECT(m17s_find(&s, M17A_T_RAW, iso_id, &in) == M17S_ERR_NOENT, "original gone with its message");
    uint32_t max_before_del = a.m.next_id;
    detail("deleted messages %u, %u, %u (with its original bytes) and the newest voice clip %u", del1, del2, iso_id,
           vclip2);
    step_end("A", 11, "Delete selected messages");
    all_ok &= step_ok;

    /* 12 */
    step_begin(12, "Recover again");
    digest(&before, 0, 0);
    EXPECT(boot() == M17S_OK, "boot");
    digest(&after, 0, 0);
    EXPECT(after.all == before.all, "state identical after the second restart");
    EXPECT(m17a_msg_get(&a, del1, &m) == M17S_ERR_NOENT && m17a_msg_get(&a, del2, &m) == M17S_ERR_NOENT, "gone");
    EXPECT(m17a_msg_rx(&a, "4X1AAA", (const uint8_t *)"new", 3, M17A_ENC_UTF8, T_GPS, &id) == M17S_OK &&
               id >= max_before_del,
           "ids never reused");
    uint32_t nv;
    EXPECT(m17a_voice_begin(&a, &nv) == M17S_OK && nv > vclip2, "voice ids never reused");
    m17a_voice_cancel(&a);
    EXPECT(m17s_check(&s) == 0, "store consistent");
    detail("deletions persisted; new message id %u and new clip id %u are above every earlier id", id, nv);
    step_end("A", 12, "Recover again");
    all_ok &= step_ok;
    return all_ok;
}

/* ---- step 13/14: power-cut sweeps over application operations ----------------------------------------------------- */
typedef struct {
    const char *name;
    int atomic;             /* 1: the outcome must be the old or the new state exactly */
    int mode;               /* digest mode for the unaffected part */
    void (*run)(void);
} op_t;

static uint32_t op_conv, op_msg, op_clip;
static void op_rx(void)
{
    uint32_t id;
    const uint8_t iso[] = { 0xE0, 0xE1, 0xE2, ' ', 'x' };
    m17a_msg_rx(&a, "4X1AAA", iso, sizeof(iso), M17A_ENC_ISO8859_8, T_GPS, &id);
}
static void op_tx(void)
{
    uint32_t id;
    m17a_msg_tx(&a, "OH2CCC", "נשלח לפני הניתוק", T_GPS, &id);
}
static void op_del(void)
{
    m17a_msg_del(&a, op_msg);
}
static void op_fav(void)
{
    m17a_msg_favorite(&a, op_msg, true);
}
static void op_draft(void)
{
    m17a_draft_put(&a, op_conv, "טיוטה חדשה שמחליפה את הישנה");
}
static void op_markread(void)
{
    m17a_conv_mark_read(&a, op_conv);
}
static void op_convdel(void)
{
    m17a_conv_del(&a, op_conv);
}
static void op_prefs(void)
{
    m17a_prefs_t p;
    m17a_prefs_load(&a, &p);
    p.language = (uint8_t)!p.language;
    p.font_size = 2;
    p.volume = 3;
    p.rec_codec = M17A_CODEC_3200;
    m17a_prefs_save(&a, &p);
}
static void op_voice(void)
{
    uint32_t id;
    uint8_t fr[160];
    for (unsigned i = 0; i < sizeof(fr); i++) {
        fr[i] = (uint8_t)(i ^ 0x5Au);
    }
    if (m17a_voice_begin(&a, &id) != M17S_OK) {
        return;
    }
    for (int k = 0; k < 8; k++) {
        if (m17a_voice_append(&a, fr, sizeof(fr)) != M17S_OK) {
            return;
        }
    }
    m17a_voice_commit(&a, M17A_CODEC_1600, 6400, T_GPS, NULL, M17A_VF_LOCAL, 0);
}
static void op_voicedel(void)
{
    m17a_voice_del(&a, op_clip);
}

static const op_t ops[] = {
    { "receive a message (ISO-8859-8, original kept)", 1, 0, op_rx },
    { "create an outgoing message", 1, 0, op_tx },
    { "delete a message with its original bytes", 1, 0, op_del },
    { "mark a message favorite", 1, 0, op_fav },
    { "replace a Hebrew draft", 1, 0, op_draft },
    { "mark a conversation read (several records)", 0, DG_NO_UNREAD, op_markread },
    { "delete a conversation (several records)", 0, 0, op_convdel },
    { "save preferences (several groups)", 0, DG_NO_PREFS, op_prefs },
    { "record a voice clip (8 chunks + meta)", 1, 0, op_voice },
    { "delete a voice clip", 1, 0, op_voicedel },
};
#define NOPS (sizeof(ops) / sizeof(ops[0]))

typedef struct {
    unsigned cuts, old_state, new_state, partial, bad, second_boot_diff, held_changed, resumed;
    uint64_t ops;
} sweep_t;

static int conv_invariant(uint32_t conv)
{
    /* after a cut inside conversation deletion: if the conversation record is gone, none of its messages remain */
    char peer[12];
    uint8_t fl;
    if (m17a_conv_get(&a, conv, peer, &fl, NULL, NULL) == M17S_OK) {
        return 1;
    }
    uint32_t ids[4];
    return m17a_conv_msgs(&a, conv, 0, ids, 4) == 0;
}

static int prefs_each_old_or_new(const m17a_prefs_t *o, const m17a_prefs_t *nw)
{
    m17a_prefs_t p;
    m17a_prefs_load(&a, &p);
    const uint8_t *x = (const uint8_t *)&p, *y = (const uint8_t *)o, *z = (const uint8_t *)nw;
    for (size_t i = 0; i < sizeof(p); i++) {
        if (x[i] != y[i] && x[i] != z[i]) {
            return 0;
        }
    }
    return 1;
}

static int sweep_all(const snap_t *base, int stride, sweep_t *res)
{
    int all_ok = 1;
    for (size_t i = 0; i < NOPS; i++) {
        const op_t *op = &ops[i];
        sweep_t *r = &res[i];
        memset(r, 0, sizeof(*r));
        snap_load(base);
        boot();
        dg_t dg_old, dg_old_part;
        digest(&dg_old, 0, 0);
        digest(&dg_old_part, op->mode, op->run == op_convdel ? op_conv : 0);
        uint32_t held0 = rep.held;
        m17a_prefs_t p_old, p_new;
        m17a_prefs_load(&a, &p_old);
        uint64_t n0 = dev_ops();
        op->run();
        r->ops = dev_ops() - n0;
        boot();
        dg_t dg_new;
        digest(&dg_new, 0, 0);
        m17a_prefs_load(&a, &p_new);
        for (uint64_t k = 0; k < r->ops; k += (uint64_t)stride) {
            for (int mode = 0; mode < 2; mode++) {
                snap_load(base);
                boot();
                radio_tx_requests = 0;
                m17s_sim_cut_after(&f, (int64_t)k, mode ? M17S_CUT_SCATTER : M17S_CUT_PREFIX);
                op->run();
                m17s_sim_power_on(&f);
                r->cuts++;
                int ok = boot() == M17S_OK && m17s_check(&s) == 0;
                dg_t g, gp;
                digest(&g, 0, 0);
                digest(&gp, op->mode, op->run == op_convdel ? op_conv : 0);
                if (g.all == dg_old.all) {
                    r->old_state++;
                } else if (g.all == dg_new.all) {
                    r->new_state++;
                } else if (!op->atomic) {
                    r->partial++;
                    if (op->run == op_convdel) {
                        ok &= gp.all == dg_old_part.all && conv_invariant(op_conv);
                    } else if (op->run == op_prefs) {
                        ok &= gp.all == dg_old_part.all && prefs_each_old_or_new(&p_old, &p_new);
                    } else {
                        ok &= gp.all == dg_old_part.all;   /* only unread flags may differ */
                    }
                } else {
                    ok = 0;
                }
                if (rep.held != held0 && op->run != op_tx) {
                    r->held_changed++;
                }
                app_outbox_tick();
                if (radio_tx_requests != 0 || rep.actions_resumed != 0) {
                    r->resumed++;
                    ok = 0;
                }
                /* a second restart changes nothing */
                boot();
                dg_t g2;
                digest(&g2, 0, 0);
                if (g2.all != g.all) {
                    r->second_boot_diff++;
                    ok = 0;
                }
                if (!ok) {
                    r->bad++;
                    if (r->bad <= 3) {
                        fprintf(stderr, "  sweep '%s': bad outcome at cut %llu (%s)\n", op->name, (unsigned long long)k,
                                mode ? "scatter" : "prefix");
                    }
                }
            }
        }
        all_ok &= r->bad == 0 && r->held_changed == 0;
    }
    return all_ok;
}

static int part_a_sweeps(int stride, sweep_t *res)
{
    /* the base: the state after step 12, plus a few records the operations work on */
    uint32_t id;
    EXPECT(m17a_conv_for_peer(&a, "4X1AAA", false, &op_conv) == M17S_OK, "op conv");
    const uint8_t iso[] = { 0xF9, 0xEC, ' ', '1' };
    EXPECT(m17a_msg_rx(&a, "4X1AAA", iso, sizeof(iso), M17A_ENC_ISO8859_8, T_GPS, &op_msg) == M17S_OK, "op msg");
    EXPECT(m17a_msg_rx(&a, "4X1AAA", (const uint8_t *)"unread", 6, M17A_ENC_UTF8, T_GPS, &id) == M17S_OK, "unread");
    EXPECT(m17a_msg_rx(&a, "4X1AAA", (const uint8_t *)"unread 2", 8, M17A_ENC_UTF8, T_GPS, &id) == M17S_OK, "u2");
    EXPECT(m17a_voice_begin(&a, &op_clip) == M17S_OK, "clip");
    uint8_t fr[96] = { 1, 2, 3 };
    for (int k = 0; k < 4; k++) {
        m17a_voice_append(&a, fr, sizeof(fr));
    }
    EXPECT(m17a_voice_commit(&a, M17A_CODEC_3200, 960, T_GPS, NULL, M17A_VF_LOCAL, 0) == M17S_OK, "commit");
    snap_t base = { 0 };
    snap_save(&base);
    int ok = sweep_all(&base, stride, res);
    snap_load(&base);
    boot();
    snap_free(&base);
    return ok;
}

/* ---- Part B: the Phase 19A firmware messenger through m17l_conv_store_t ---------------------------------------------- */
static unsigned fw_tx;
static uint32_t fw_now;
static uint32_t fw_send(void *ctx, uint64_t dst, uint8_t t, const uint8_t *data, size_t len)
{
    (void)ctx;
    (void)dst;
    (void)t;
    (void)data;
    (void)len;
    fw_tx++;
    return fw_tx;   /* a token; the result never comes (power goes first) */
}
#define OWN 0x00000123456Bull
static uint64_t fw_own(void *ctx)
{
    (void)ctx;
    return OWN;
}
static uint32_t fw_ms(void *ctx)
{
    (void)ctx;
    return fw_now;
}

static m17l_msgr_t mg;
static m17l_conv_state_t cs;
static m17p_conv_store_t ps;
static m17l_conv_store_t sto;
static uint8_t img[M17L_MSGR_IMG_MAX];

static void fw_init(void)
{
    m17l_msgr_ops_t o;
    memset(&o, 0, sizeof(o));
    o.send_packet = fw_send;
    o.own = fw_own;
    o.now_ms = fw_ms;
    m17l_msgr_init(&mg, &o, NULL);
    m17l_conv_state_init(&cs);
}

static int fw_save(void)
{
    size_t n = m17l_msgr_save(&mg, img, sizeof(img));
    int ok = n > 0 && sto.write(sto.ctx, M17L_STORE_REC_MSGR, img, n);
    ok &= m17l_conv_state_store(&cs, &sto);
    return ok;
}

static int fw_load(void)
{
    size_t n = 0;
    int ok = sto.read(sto.ctx, M17L_STORE_REC_MSGR, img, sizeof(img), &n) && m17l_msgr_load(&mg, img, n);
    ok &= m17l_conv_state_restore(&cs, &sto);
    return ok;
}

static int part_b(int stride, unsigned *b_cuts, unsigned *b_bad)
{
    int all_ok = 1;
    const uint64_t P1 = 0x0000000A1B2Cull, P2 = 0x0000000D3E4Full, P3 = 0x00000000F00Dull;

    step_begin(1, "Firmware messenger: receive, send, favorites (Phase 19A code, unchanged)");
    memset(&s, 0, sizeof(s));
    EXPECT(m17s_format(&s, &d, &cfg) == M17S_OK, "format");
    m17p_conv_store_init(&ps, &s, &sto);
    fw_init();
    fw_now = 1000;
    m17l_msgr_rx_sms(&mg, P1, OWN, "שלום מ-P1");
    m17l_msgr_rx_sms(&mg, P2, OWN, "CQ test");
    m17l_msgr_rx_sms(&mg, P1, OWN, "מה המצב? 73");
    m17l_msgr_rx_sms(&mg, P3, OWN, "QRV on 438.500");
    m17l_msgr_rx_sms(&mg, P2, OWN, "second from P2");
    fw_tx = 0;
    uint32_t out = m17l_msgr_send_text(&mg, P1, "on my way", M17L_VIA_PACKET);
    EXPECT(out != 0 && fw_tx == 1, "one send for the user's action");
    EXPECT(mg.n_inbox == 5, "inbox %u", mg.n_inbox);
    m17l_msgr_mark_read(&mg, mg.inbox[4].local);
    EXPECT(m17l_conv_set_fav_msg(&cs, mg.inbox[1].local, true), "fav msg");
    EXPECT(m17l_conv_set_fav_peer(&cs, P3, true), "fav peer");
    if (mg.quick_id[0]) {
        m17l_conv_set_qfav(&cs, mg.quick_id[0], true);
    }
    cs.filter = M17L_CF_UNREAD;
    uint8_t rows0[M17L_CONV_ROWS], rows1[M17L_CONV_ROWS];
    uint8_t nr0 = m17l_conv_list(&mg, &cs, M17L_CF_ALL, 0, fw_now, rows0);
    uint64_t peers0[M17L_CONV_ROWS];
    for (uint8_t i = 0; i < nr0; i++) {
        peers0[i] = m17l_conv_row_peer(&mg, rows0[i], 0);
    }
    detail("5 received SMS from 3 stations (Hebrew included), 1 packet message handed to the radio, result pending");
    detail("favorites: 1 message, 1 conversation, 1 quick reply; list filter 'unread'");
    step_end("B", 1, "Firmware messenger: receive, send, favorites (Phase 19A code, unchanged)");
    all_ok &= step_ok;

    step_begin(2, "Store through m17l_conv_store_t on M17P, power off, restart");
    EXPECT(fw_save(), "save");
    size_t img_len = m17l_msgr_save(&mg, img, sizeof(img));
    detail("records: MSGR image %u B (max %u), CONV image %u B max; %u writes, %u failures", (unsigned)img_len,
           (unsigned)M17L_MSGR_IMG_MAX, (unsigned)M17L_CONV_IMG_MAX, ps.writes, ps.failures);
    m17l_msgr_t before = mg;
    m17l_conv_state_t cs_before = cs;
    memset(&mg, 0, sizeof(mg));
    memset(&cs, 0, sizeof(cs));
    memset(&s, 0, sizeof(s));
    EXPECT(m17s_mount(&s, &d, &cfg) == M17S_OK, "mount");
    m17p_conv_store_init(&ps, &s, &sto);
    fw_init();
    fw_now = 5000;
    fw_tx = 0;
    EXPECT(fw_load(), "load");
    step_end("B", 2, "Store through m17l_conv_store_t on M17P, power off, restart");
    all_ok &= step_ok;

    step_begin(3, "Firmware state recovered; nothing resumes");
    EXPECT(mg.n_inbox == before.n_inbox && mg.n_sent == before.n_sent, "counts");
    int same = 1;
    for (unsigned i = 0; i < mg.n_inbox; i++) {
        same &= mg.inbox[i].local == before.inbox[i].local && mg.inbox[i].peer == before.inbox[i].peer &&
                strcmp(mg.inbox[i].text, before.inbox[i].text) == 0 &&
                (mg.inbox[i].flags & M17L_MSG_F_UNREAD) == (before.inbox[i].flags & M17L_MSG_F_UNREAD);
    }
    EXPECT(same, "inbox identical (text, peer, id, unread)");
    EXPECT(memcmp(cs.fav_msg, cs_before.fav_msg, sizeof(cs.fav_msg)) == 0 &&
               memcmp(cs.fav_peer, cs_before.fav_peer, sizeof(cs.fav_peer)) == 0 &&
               memcmp(cs.qfav, cs_before.qfav, sizeof(cs.qfav)) == 0 && cs.filter == cs_before.filter,
           "favorites and filter");
    EXPECT(before.sent[0].state == M17L_MSG_SENDING, "was in flight");
    EXPECT(mg.sent[0].state == M17L_MSG_FAILED, "in-flight message loads FAILED (manual resend)");
    for (int t = 0; t < 600; t++) {
        fw_now += 100;
        m17l_msgr_poll(&mg);
    }
    EXPECT(fw_tx == 0, "no transmission after restart: %u", fw_tx);
    uint8_t nr1 = m17l_conv_list(&mg, &cs, M17L_CF_ALL, 0, fw_now, rows1);
    int order_same = nr1 == nr0;
    for (uint8_t i = 0; order_same && i < nr1; i++) {
        order_same &= m17l_conv_row_peer(&mg, rows1[i], 0) == peers0[i];
    }
    EXPECT(nr1 == nr0, "same conversations");
    detail("inbox, unread marks, favorites and filter identical; the in-flight message reads FAILED (resend by hand)");
    detail("60 s of messenger polling after the restart: %u transmissions", fw_tx);
    detail("conversation order after restart: %s (the Phase 19A image keeps no time stamps; see KNOWN_ISSUES K18B-6)",
           order_same ? "same" : "DIFFERENT");
    step_end("B", 3, "Firmware state recovered; nothing resumes");
    all_ok &= step_ok;

    step_begin(4, "Power cut at every program/erase of an image rewrite");
    /* base: the stored images; the operation: a new message arrives and both images are written again */
    snap_t base = { 0 };
    snap_save(&base);
    uint8_t old_img[M17L_MSGR_IMG_MAX], new_img[M17L_MSGR_IMG_MAX];
    size_t old_n = m17l_msgr_save(&mg, old_img, sizeof(old_img));
    m17l_msgr_rx_sms(&mg, P2, OWN, "הודעה חדשה לפני הניתוק");
    m17l_conv_set_fav_peer(&cs, P2, true);
    size_t new_n = m17l_msgr_save(&mg, new_img, sizeof(new_img));
    uint64_t n0 = dev_ops();
    fw_save();
    uint64_t nops = dev_ops() - n0;
    unsigned cuts = 0, bad = 0, old_c = 0, new_c = 0;
    m17l_msgr_t mnew = mg;
    m17l_conv_state_t csnew = cs;
    for (uint64_t k = 0; k < nops; k += (uint64_t)stride) {
        for (int mode = 0; mode < 2; mode++) {
            snap_load(&base);
            memset(&s, 0, sizeof(s));
            m17s_mount(&s, &d, &cfg);
            m17p_conv_store_init(&ps, &s, &sto);
            mg = mnew;
            cs = csnew;
            m17s_sim_cut_after(&f, (int64_t)k, mode ? M17S_CUT_SCATTER : M17S_CUT_PREFIX);
            fw_save();
            m17s_sim_power_on(&f);
            memset(&s, 0, sizeof(s));
            int ok = m17s_mount(&s, &d, &cfg) == M17S_OK && m17s_check(&s) == 0;
            m17p_conv_store_init(&ps, &s, &sto);
            size_t n = 0;
            uint8_t got[M17L_MSGR_IMG_MAX];
            ok &= sto.read(sto.ctx, M17L_STORE_REC_MSGR, got, sizeof(got), &n);
            if (ok && n == old_n && memcmp(got, old_img, n) == 0) {
                old_c++;
            } else if (ok && n == new_n && memcmp(got, new_img, n) == 0) {
                new_c++;
            } else {
                ok = 0;
            }
            fw_init();
            ok &= m17l_msgr_load(&mg, got, n);
            m17l_conv_state_t c2;
            m17l_conv_state_init(&c2);
            m17l_conv_state_restore(&c2, &sto);   /* old or new favorites; never garbage (CRC in the image) */
            ok &= c2.fav_peer[0] == csnew.fav_peer[0];
            cuts++;
            bad += !ok;
        }
    }
    *b_cuts = cuts;
    *b_bad = bad;
    EXPECT(bad == 0, "%u bad outcomes", bad);
    detail("%u cuts over %llu device operations: %u read the old image, %u the new one, %u anything else", cuts,
           (unsigned long long)nops, old_c, new_c, bad);
    snap_free(&base);
    step_end("B", 4, "Power cut at every program/erase of an image rewrite");
    all_ok &= step_ok;
    return all_ok;
}

/* ------------------------------------------------------------------------------------------------------------------ */
int main(int argc, char **argv)
{
    unsigned kib = 128, seed = 1;
    int stride = 1;
    const char *json = NULL;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--kib") && i + 1 < argc) {
            kib = (unsigned)atoi(argv[++i]);
        } else if (!strcmp(argv[i], "--seed") && i + 1 < argc) {
            seed = (unsigned)atoi(argv[++i]);
        } else if (!strcmp(argv[i], "--json") && i + 1 < argc) {
            json = argv[++i];
        } else if (!strcmp(argv[i], "--quick")) {
            stride = 7;
        } else if (!strcmp(argv[i], "--quiet")) {
            quiet = 1;
        } else {
            fprintf(stderr, "usage: msgr_sim [--kib N] [--seed S] [--json FILE] [--quick] [--quiet]\n");
            return 2;
        }
    }
    if (kib < 32 || kib > 4096) {
        fprintf(stderr, "--kib: 32..4096\n");
        return 2;
    }
    if (json) {
        jf = fopen(json, "w");
        if (!jf) {
            perror(json);
            return 2;
        }
        fprintf(jf, "{\n  \"label\": \"SIMULATION\",\n  \"tool\": \"msgr_sim\",\n  \"contract\": \"%s\",\n", M17A_CONTRACT);
        fprintf(jf, "  \"area_kib\": %u,\n  \"seed\": %u,\n  \"stride\": %d,\n  \"steps\": [", kib, seed, stride);
    }
    say("M17Link messenger persistence simulator (Phase 18B.4) - SIMULATION ONLY: synthetic flash, no radio, no RF\n");
    say("area %u KiB of synthetic NOR (4 KiB sectors, 256 B pages), seed %u, contract %s\n", kib, seed, M17A_CONTRACT);
    clock_t t0 = clock();
    m17s_sim_init(&f, 4096, kib / 4u, 256, 4, seed);
    m17s_sim_dev(&f, &d);
    memset(&cfg, 0, sizeof(cfg));
    cfg.work = work;
    cfg.work_size = sizeof(work);
    m17a_default_cats(kib * 1024u, cats, 8);
    cfg.cats = cats;
    int ok = m17s_mount(&s, &d, &cfg) == M17S_OK && m17a_open(&a, &s) == M17S_OK;

    say("\n=== Part A: application storage contract %s ===", M17A_CONTRACT);
    ok &= part_a(seed);

    sweep_t res[NOPS];
    step_begin(13, "Simulate interrupted storage operations");
    int sw = part_a_sweeps(stride, res);
    unsigned total_cuts = 0;
    for (size_t i = 0; i < NOPS; i++) {
        total_cuts += res[i].cuts;
        detail("%-46s %4llu dev ops, %4u cuts: old %u, new %u, partial %u, bad %u", ops[i].name,
               (unsigned long long)res[i].ops, res[i].cuts, res[i].old_state, res[i].new_state, res[i].partial,
               res[i].bad);
    }
    EXPECT(total_cuts > 0, "cuts");
    step_end("A", 13, "Simulate interrupted storage operations");
    ok &= step_ok;

    step_begin(14, "Verify recovery behavior");
    unsigned bad = 0, resumed = 0, held = 0, second = 0, partial = 0;
    for (size_t i = 0; i < NOPS; i++) {
        bad += res[i].bad;
        resumed += res[i].resumed;
        held += res[i].held_changed;
        second += res[i].second_boot_diff;
        partial += res[i].partial;
    }
    EXPECT(sw && bad == 0, "bad %u", bad);
    EXPECT(resumed == 0, "resumed %u", resumed);
    EXPECT(held == 0, "held changed %u", held);
    EXPECT(second == 0, "second boot %u", second);
    detail("%u power cuts (prefix and scattered tears): every single-record operation left the old or the new state",
           total_cuts);
    detail("multi-record operations left %u valid intermediate states (each record old or new; no orphans)", partial);
    detail("after every cut: store consistent, no transmission requested, held count unchanged, restart idempotent");
    step_end("A", 14, "Verify recovery behavior");
    ok &= step_ok;

    say("\n=== Part B: Phase 19A firmware messenger through m17l_conv_store_t on M17P ===");
    unsigned bc = 0, bb = 0;
    ok &= part_b(stride, &bc, &bb);

    double secs = (double)(clock() - t0) / CLOCKS_PER_SEC;
    say("\nRESULT: %s - %u checks passed, %u failed, %u + %u power cuts, %.1f s\n", ok && !checks_bad ? "PASS" : "FAIL",
        checks_ok, checks_bad, total_cuts, bc, secs);
    say("Label: SIMULATION. This shows the software's behaviour on modelled flash; it does not show that a radio's\n"
        "flash behaves like the model, and no region of a radio's flash is approved for this storage.\n");
    if (jf) {
        fprintf(jf, "\n  ],\n  \"sweeps\": [");
        for (size_t i = 0; i < NOPS; i++) {
            fprintf(jf, "%s\n    {\"op\": ", i ? "," : "");
            json_str(ops[i].name);
            fprintf(jf,
                    ", \"atomic\": %s, \"device_ops\": %llu, \"cuts\": %u, \"old\": %u, \"new\": %u, \"partial\": %u, "
                    "\"bad\": %u, \"resumed\": %u}",
                    ops[i].atomic ? "true" : "false", (unsigned long long)res[i].ops, res[i].cuts, res[i].old_state,
                    res[i].new_state, res[i].partial, res[i].bad, res[i].resumed);
        }
        fprintf(jf, "\n  ],\n  \"firmware_image_cuts\": %u,\n  \"firmware_image_bad\": %u,\n", bc, bb);
        fprintf(jf, "  \"checks_passed\": %u,\n  \"checks_failed\": %u,\n  \"pass\": %s\n}\n", checks_ok, checks_bad,
                ok && !checks_bad ? "true" : "false");
        fclose(jf);
    }
    m17s_sim_free(&f);
    return ok && !checks_bad ? 0 : 1;
}
