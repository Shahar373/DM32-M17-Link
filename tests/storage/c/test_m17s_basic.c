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

int main(void)
{
    test_blank_mount_put_get();
    test_fill_and_gc();
    test_full_and_quota();
    test_blob();
    test_foreign_and_newer();
    T_DONE("test_m17s_basic");
}
