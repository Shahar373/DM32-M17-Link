/* SPDX-License-Identifier: MIT */
/* Basic behaviour of the m17s store on synthetic flash (SIMULATION). */
#include "m17s.h"
#include "m17s_sim.h"
#include "t_common.h"

static m17s_cfg_t cfg(void)
{
    m17s_cfg_t c;
    memset(&c, 0, sizeof(c));
    c.work = t_work;
    c.work_size = sizeof(t_work);
    return c;
}

static void test_blank_mount_put_get(void)
{
    m17s_sim_t f;
    m17s_dev_t d;
    m17s_t s;
    m17s_cfg_t c = cfg();
    CHECK_EQ(m17s_sim_init(&f, 4096, 8, 256, 4, 1), 0);
    m17s_sim_dev(&f, &d);
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    CHECK_EQ(s.nfree, 8);
    const char *msg = "שלום עולם hello";
    CHECK_EQ(m17s_put(&s, 1, 7, 1, msg, (uint16_t)strlen(msg)), M17S_OK);
    char buf[64];
    uint16_t len = 0;
    uint8_t ver = 0;
    CHECK_EQ(m17s_get(&s, 1, 7, buf, sizeof(buf), &len, &ver), M17S_OK);
    CHECK_EQ(len, strlen(msg));
    CHECK(memcmp(buf, msg, len) == 0);
    CHECK_EQ(ver, 1);
    /* update, then remount */
    CHECK_EQ(m17s_put(&s, 1, 7, 2, "v2", 2), M17S_OK);
    CHECK_EQ(m17s_check(&s), 0);
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    CHECK_EQ(m17s_get(&s, 1, 7, buf, sizeof(buf), &len, &ver), M17S_OK);
    CHECK_EQ(len, 2);
    CHECK_EQ(ver, 2);
    CHECK_EQ(s.st.dup_resolved, 0);
    /* identical write is skipped */
    uint64_t before = s.st.bytes_programmed;
    CHECK_EQ(m17s_put(&s, 1, 7, 2, "v2", 2), M17S_OK);
    CHECK_EQ(s.st.bytes_programmed, before);
    /* delete */
    CHECK_EQ(m17s_del(&s, 1, 7), M17S_OK);
    CHECK_EQ(m17s_get(&s, 1, 7, buf, sizeof(buf), &len, &ver), M17S_ERR_NOENT);
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    CHECK_EQ(m17s_get(&s, 1, 7, buf, sizeof(buf), &len, &ver), M17S_ERR_NOENT);
    CHECK_EQ(m17s_check(&s), 0);
    CHECK_EQ(f.violations_page + f.violations_align + f.violations_01, 0);
    m17s_sim_free(&f);
}

static void test_fill_and_gc(void)
{
    m17s_sim_t f;
    m17s_dev_t d;
    m17s_t s;
    m17s_cfg_t c = cfg();
    CHECK_EQ(m17s_sim_init(&f, 4096, 6, 256, 4, 2), 0);
    m17s_sim_dev(&f, &d);
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    uint8_t p[100];
    /* 20 keys rewritten 500 times: needs many collections */
    for (int i = 0; i < 10000; i++) {
        memset(p, i & 0xFF, sizeof(p));
        p[0] = (uint8_t)(i % 20);
        int r = m17s_put(&s, 2, (uint32_t)(i % 20), 1, p, sizeof(p));
        if (r != M17S_OK) {
            fprintf(stderr, "put %d: %s\n", i, m17s_strerror(r));
            CHECK(0);
            break;
        }
    }
    CHECK(s.st.gc_runs > 0);
    CHECK_EQ(m17s_check(&s), 0);
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    for (int k = 0; k < 20; k++) {
        uint8_t b[128];
        uint16_t len;
        CHECK_EQ(m17s_get(&s, 2, (uint32_t)k, b, sizeof(b), &len, NULL), M17S_OK);
        CHECK_EQ(b[0], k);
        CHECK_EQ(b[1], (9980 + k) & 0xFF);
    }
    /* erase spread */
    uint32_t mn = 0xFFFFFFFF, mx = 0;
    for (uint32_t i = 0; i < 6; i++) {
        mn = f.erase_count[i] < mn ? f.erase_count[i] : mn;
        mx = f.erase_count[i] > mx ? f.erase_count[i] : mx;
    }
    printf("fill_and_gc: erases min %u max %u, gc %u, WA %.2f, max page programs %u\n", mn, mx, s.st.gc_runs,
           (double)f.prog_bytes / (10000.0 * 100.0), f.max_page_progs);
    CHECK(mx - mn <= 20);
    m17s_sim_free(&f);
}

static void test_full_and_quota(void)
{
    m17s_sim_t f;
    m17s_dev_t d;
    m17s_t s;
    m17s_cfg_t c = cfg();
    m17s_cat_t cats[] = { { 3, 2000 }, { 4, 0 }, { 0, 0 } };
    c.cats = cats;
    CHECK_EQ(m17s_sim_init(&f, 4096, 4, 256, 4, 3), 0);
    m17s_sim_dev(&f, &d);
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    uint8_t p[200];
    memset(p, 0x41, sizeof(p));
    int n3 = 0, r;
    while ((r = m17s_put(&s, 3, (uint32_t)n3, 1, p, sizeof(p))) == M17S_OK) {
        n3++;
    }
    CHECK_EQ(r, M17S_ERR_QUOTA);
    CHECK_EQ(n3, 2000 / (int)m17s_rec_size(&s, 200));
    int n4 = 0;
    while ((r = m17s_put(&s, 4, (uint32_t)n4, 1, p, sizeof(p))) == M17S_OK) {
        n4++;
    }
    CHECK_EQ(r, M17S_ERR_FULL);
    CHECK(s.live_total <= s.limit);
    CHECK_EQ(m17s_check(&s), 0);
    /* after deleting, room comes back through garbage collection */
    for (int i = 0; i < n4; i += 2) {
        CHECK_EQ(m17s_del(&s, 4, (uint32_t)i), M17S_OK);
    }
    CHECK_EQ(m17s_put(&s, 4, 1000, 1, p, sizeof(p)), M17S_OK);
    CHECK_EQ(m17s_check(&s), 0);
    printf("full_and_quota: %d type-3 records (quota), %d type-4 records (full), limit %u\n", n3, n4, s.limit);
    m17s_sim_free(&f);
}

static void test_blob(void)
{
    m17s_sim_t f;
    m17s_dev_t d;
    m17s_t s;
    m17s_cfg_t c = cfg();
    CHECK_EQ(m17s_sim_init(&f, 4096, 8, 256, 4, 4), 0);
    m17s_sim_dev(&f, &d);
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    static uint8_t voice[12000];
    for (unsigned i = 0; i < sizeof(voice); i++) {
        voice[i] = (uint8_t)(i * 7u);
    }
    CHECK_EQ(m17s_blob_begin(&s, 9, 1), M17S_OK);
    for (unsigned o = 0; o < sizeof(voice); o += 4000) {
        CHECK_EQ(m17s_blob_append(&s, voice + o, 4000), M17S_OK);
    }
    CHECK_EQ(m17s_blob_commit(&s, 1, "meta", 4), M17S_OK);
    static uint8_t back[12000];
    CHECK_EQ(m17s_blob_read(&s, 9, 1, 0, back, sizeof(back)), M17S_OK);
    CHECK(memcmp(back, voice, sizeof(voice)) == 0);
    CHECK_EQ(m17s_blob_read(&s, 9, 1, 3990, back, 30), M17S_OK);
    CHECK(memcmp(back, voice + 3990, 30) == 0);
    /* an unfinished blob disappears at the next mount */
    CHECK_EQ(m17s_blob_begin(&s, 9, 2), M17S_OK);
    CHECK_EQ(m17s_blob_append(&s, voice, 3000), M17S_OK);
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
    CHECK_EQ(s.st.orphans_dropped, 1);
    uint32_t tot;
    CHECK_EQ(m17s_blob_size(&s, 9, 2, &tot), M17S_ERR_NOENT);
    CHECK_EQ(m17s_blob_size(&s, 9, 1, &tot), M17S_OK);
    CHECK_EQ(tot, 12000);
    CHECK_EQ(m17s_del(&s, 9, 1), M17S_OK);
    CHECK_EQ(s.live_total, 0);
    CHECK_EQ(m17s_check(&s), 0);
    m17s_sim_free(&f);
}

static void test_foreign_and_newer(void)
{
    m17s_sim_t f;
    m17s_dev_t d;
    m17s_t s;
    m17s_cfg_t c = cfg();
    CHECK_EQ(m17s_sim_init(&f, 4096, 4, 256, 4, 5), 0);
    m17s_sim_dev(&f, &d);
    for (uint32_t i = 0; i < 4 * 4096; i += 3) {
        f.mem[i] = (uint8_t)i;   /* someone else's data */
    }
    uint64_t pb = f.prog_bytes, eb = f.erases;
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_ERR_FOREIGN);
    CHECK_EQ(m17s_put(&s, 1, 1, 1, "x", 1), M17S_ERR_FOREIGN);
    CHECK_EQ(f.prog_bytes, pb);
    CHECK_EQ(f.erases, eb);
    CHECK_EQ(m17s_format(&s, &d, &c), M17S_OK);
    CHECK_EQ(m17s_put(&s, 1, 1, 1, "x", 1), M17S_OK);
    /* a newer format version: read only, nothing written */
    f.mem[4] = M17S_FMT + 1;
    uint32_t crc = m17s_crc32(0, f.mem, 20);
    memcpy(f.mem + 20, &crc, 4);
    pb = f.prog_bytes;
    CHECK_EQ(m17s_mount(&s, &d, &c), M17S_ERR_NEWER);
    CHECK_EQ(m17s_put(&s, 1, 2, 1, "y", 1), M17S_ERR_NEWER);
    CHECK_EQ(f.prog_bytes, pb);
    m17s_sim_free(&f);
}

/* A power cut in the first write that a new area ever sees, and in the repair of it (the campaign found it with seed 19) */
static void test_cut_in_the_first_header(void)
{
    static const uint32_t G[][3] = { { 4096, 8, 4 }, { 4096, 16, 1 }, { 4096, 5, 16 }, { 1024, 12, 8 }, { 4096, 32, 4 } };
    int torn = 0;
    for (uint64_t seed = 0; seed < 1000; seed++) {
        m17s_sim_t f;
        m17s_dev_t d;
        m17s_t s;
        m17s_cfg_t c = cfg();
        const uint32_t *g = G[seed % 5u];
        m17s_cut_mode_t mode = seed & 1u ? M17S_CUT_SCATTER : M17S_CUT_PREFIX;
        CHECK_EQ(m17s_sim_init(&f, g[0], g[1], 256, g[2], seed + 1u), 0);
        m17s_sim_dev(&f, &d);
        CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
        m17s_sim_cut_after(&f, 0, mode);
        CHECK(m17s_put(&s, 1, 1, 1, "x", 1) != M17S_OK);
        for (int again = 0; again < 3; again++) {   /* the repair is cut too: its erase, then its header */
            m17s_sim_power_on(&f);
            m17s_sim_cut_after(&f, again & 1, mode);
            int r = m17s_mount(&s, &d, &c);
            CHECK(!f.powered || r == M17S_OK);
            torn += !f.powered;
        }
        m17s_sim_power_on(&f);
        CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
        CHECK_EQ(m17s_put(&s, 1, 1, 1, "x", 1), M17S_OK);
        CHECK_EQ(m17s_check(&s), 0);
        m17s_sim_free(&f);
    }
    CHECK(torn > 500);
}

/* One wrong bit, or one byte elsewhere, and it is someone else's data as before: nothing is written */
static void test_nearly_a_torn_header_is_foreign(void)
{
    for (int k = 0; k < 4; k++) {
        m17s_sim_t f;
        m17s_dev_t d;
        m17s_t s;
        m17s_cfg_t c = cfg();
        CHECK_EQ(m17s_sim_init(&f, 4096, 4, 256, 4, 5), 0);
        m17s_sim_dev(&f, &d);
        CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
        CHECK_EQ(m17s_put(&s, 1, 1, 1, "x", 1), M17S_OK);
        uint8_t h[24];
        memcpy(h, f.mem, sizeof(h));
        memset(f.mem, 0xFF, 4 * 4096);
        memcpy(f.mem, h, sizeof(h));
        f.mem[20] |= (uint8_t)~h[20];            /* its CRC is not finished */
        if (k == 0) {
            f.mem[0] &= 0;
        } else if (k == 1) {
            f.mem[4095] = 0x7F;
        } else if (k == 2) {
            f.mem[2 * 4096 + 100] = 0;
        } else {
            f.mem[16] = 0xFE;
        }
        uint64_t pb = f.prog_bytes, eb = f.erases;
        CHECK_EQ(m17s_mount(&s, &d, &c), M17S_ERR_FOREIGN);
        CHECK_EQ(m17s_put(&s, 1, 1, 1, "x", 1), M17S_ERR_FOREIGN);
        CHECK_EQ(f.prog_bytes, pb);
        CHECK_EQ(f.erases, eb);
        m17s_sim_free(&f);
    }
}

/* S8-68: one cut in any step of the first write or the format, and then up to three more in the repair */
static void test_cuts_before_the_area_is_known(void)
{
    int torn = 0;
    for (uint64_t seed = 0; seed < 6000; seed++) {
        m17s_sim_t f;
        m17s_dev_t d;
        m17s_t s;
        m17s_cfg_t c = cfg();
        m17s_cut_mode_t mode = seed & 1u ? M17S_CUT_SCATTER : M17S_CUT_PREFIX;
        CHECK_EQ(m17s_sim_init(&f, 4096, seed % 7u ? 8 : 3, 256, seed % 3u ? 4 : 16, seed + 1u), 0);
        m17s_sim_dev(&f, &d);
        CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
        m17s_sim_cut_after(&f, (int64_t)(seed / 2u % 6u), mode);
        if (seed % 5u == 0) {
            m17s_format(&s, &d, &c);
        } else {
            m17s_put(&s, 1, 1, 1, "hello", 5);
        }
        for (uint64_t again = 0; again < seed % 4u; again++) {
            m17s_sim_power_on(&f);
            m17s_sim_cut_after(&f, (int64_t)((seed / 12u + again) % 4u), mode);
            int r = m17s_mount(&s, &d, &c);
            CHECK(!f.powered || r == M17S_OK);
            torn += !f.powered;
        }
        m17s_sim_power_on(&f);
        CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
        CHECK_EQ(m17s_put(&s, 1, 1, 1, "x", 1), M17S_OK);
        CHECK_EQ(m17s_check(&s), 0);
        m17s_sim_free(&f);
    }
    printf("cuts_before_the_area_is_known: %d repairs cut\n", torn);
    CHECK(torn > 1000);
}

/* S8-69: a blank area with a few bytes of somebody else is refused, and not one byte of it changes */
static void test_foreign_bytes_are_never_erased(void)
{
    static const struct { uint32_t at; const char *text; uint32_t sector, unit; } X[] = {
        { 8, "MY-DATA!", 0, 4 }, { 8, "MY-DATA!", 2, 4 }, { 8, "SERIAL01", 0, 16 }, { 20, "KEY1", 0, 4 }, { 24, "CALIBRAT", 0, 4 },
        { 24, "CALIBRAT", 0, 16 }, { 0, "M71P", 0, 4 }, { 100, "SOMEONE ELSE", 1, 4 },
    };
    for (unsigned k = 0; k < sizeof(X) / sizeof(X[0]) + 4u; k++) {
        m17s_sim_t f;
        m17s_dev_t d;
        m17s_t s;
        m17s_cfg_t c = cfg();
        unsigned n = (unsigned)(sizeof(X) / sizeof(X[0]));
        CHECK_EQ(m17s_sim_init(&f, 4096, 4, 256, k < n ? X[k].unit : 4, 5), 0);
        m17s_sim_dev(&f, &d);
        if (k < n) {
            memcpy(f.mem + X[k].sector * 4096u + X[k].at, X[k].text, strlen(X[k].text));
        } else {   /* a whole header of a newer format with one flipped bit of its CRC; then ours torn in two sectors, one not possible */
            CHECK_EQ(m17s_mount(&s, &d, &c), M17S_OK);
            CHECK_EQ(m17s_put(&s, 1, 1, 1, "x", 1), M17S_OK);
            memset(f.mem + 24, 0xFF, 4096 - 24);
            if (k < n + 2u) {
                f.mem[4] = (uint8_t)(2u + k - n);
                uint32_t crc = m17s_crc32(0, f.mem, 20) ^ 1u;
                memcpy(f.mem + 20, &crc, 4);
            } else {
                f.mem[20] = 0xFF;
                memcpy(f.mem + 4096, f.mem, 24);
                f.mem[4096 + (k == n + 2u ? 4u : 16u)] = 0;
            }
        }
        uint8_t *was = (uint8_t *)malloc(4u * 4096u);
        memcpy(was, f.mem, 4u * 4096u);
        CHECK_EQ(m17s_mount(&s, &d, &c), M17S_ERR_FOREIGN);
        CHECK_EQ(m17s_put(&s, 1, 1, 1, "x", 1), M17S_ERR_FOREIGN);
        CHECK(!memcmp(was, f.mem, 4u * 4096u));
        free(was);
        m17s_sim_free(&f);
    }
}

int main(void)
{
    test_blank_mount_put_get();
    test_fill_and_gc();
    test_full_and_quota();
    test_blob();
    test_foreign_and_newer();
    test_cut_in_the_first_header();
    test_nearly_a_torn_header_is_foreign();
    test_cuts_before_the_area_is_known();
    test_foreign_bytes_are_never_erased();
    T_DONE("test_m17s_basic");
}
