/* SPDX-License-Identifier: MIT */
/*
 * Phase 18B campaigns on synthetic flash (SIMULATION ONLY: no device, no radio):
 *
 *   m17b_campaign voice     [--json F]                   18B.5 voice clips: capacity, overhead, interrupted
 *                                                        recording, cancel, independent deletion, retention, fragmentation
 *   m17b_campaign endurance [--ops N] [--restarts R] [--cuts C] [--kib K] [--seed S] [--json F] [--pick legacy]
 *                           [--progress N]   (Phase 25.1: a progress line every N ops; default 50000)
 *     --pick legacy: the original random-id pick (kept so the regression seeds replay the same sequence)
 *                                                        18B.7 mixed text + voice through m17a@1.0 with an
 *                                                        application-level shadow model, restarts and power cuts
 *   m17b_campaign corrupt   [--json F]                   18B.7 malformed metadata with VALID checksums, damaged sector
 *                                                        headers and index fields
 *   m17b_campaign perf      [--json F]                   18B.6 latency, efficiency and RAM for 64 KiB .. 1 MiB
 *
 * Deterministic: the same seed gives the same run. Device times are ESTIMATES (m17s_sim.h timing model).
 */
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "m17a.h"
#include "m17s.h"
#include "m17s_model.h"
#include "m17s_sim.h"

static m17s_sim_t F;
static m17s_dev_t D;
static m17s_t S;
static m17s_cfg_t C;
static m17a_t A;
static m17s_cat_t CATS[8];
static uint64_t work64[512];
static FILE *J;
static int fails;
static uint64_t rs = 1;
static uint32_t head_moves_total;   /* summed over mounts (S is cleared by each mount) */
static uint64_t cur_op;

static uint64_t rnd(void)
{
    rs ^= rs << 13;
    rs ^= rs >> 7;
    rs ^= rs << 17;
    return rs;
}
static uint32_t rn(uint32_t n) { return n ? (uint32_t)(rnd() % n) : 0; }
static double now_s(void) { return (double)clock() / CLOCKS_PER_SEC; }

#define REQUIRE(c, ...)                                                                                                \
    do {                                                                                                               \
        if (!(c)) {                                                                                                    \
            fails++;                                                                                                   \
            fprintf(stderr, "FAIL %s:%d: %s: ", __FILE__, __LINE__, #c);                                               \
            fprintf(stderr, __VA_ARGS__);                                                                              \
            fprintf(stderr, "\n");                                                                                     \
        }                                                                                                              \
    } while (0)

static void flash_open(uint32_t kib, uint64_t seed, bool quotas)
{
    m17s_sim_free(&F);
    m17s_sim_init(&F, 4096, kib / 4u, 256, 4, seed);
    m17s_sim_dev(&F, &D);
    memset(&C, 0, sizeof(C));
    C.work = work64;
    C.work_size = sizeof(work64);
    if (quotas) {
        m17a_default_cats(kib * 1024u, CATS, 8);
        C.cats = CATS;
    }
    memset(&S, 0, sizeof(S));
    m17s_mount(&S, &D, &C);
    m17a_open(&A, &S);
}

static int reboot(void)
{
    m17s_sim_power_on(&F);
    head_moves_total += S.st.head_moves;
    memset(&S, 0, sizeof(S));
    int r = m17s_mount(&S, &D, &C);
    if (r != M17S_OK) {
        return r;
    }
    r = m17a_open(&A, &S);
    if (r != M17S_OK) {
        return r;
    }
    m17a_report_t rep;
    return m17a_recover(&A, &rep);
}

static const m17a_time_t TG = { 852076800u, M17M_TQ_GPS };

/* ================================================================================================================ */
/* 18B.5 voice                                                                                                       */
/* ================================================================================================================ */
static uint8_t frame_byte(uint32_t clip, uint32_t i)
{
    uint32_t x = clip * 2654435761u + i * 40503u;
    x ^= x >> 15;
    return (uint8_t)(x * 0x9E3779B1u >> 24);
}

/* Record one clip of `bytes` codec bytes in `chunk`-byte appends. Returns the m17s result; *id the clip id. */
static int record(uint32_t bytes, uint32_t chunk, uint8_t codec, uint32_t *id, uint32_t tag, double *worst_dev_ms)
{
    static uint8_t buf[4096];
    int r = m17a_voice_begin(&A, id);
    if (r != M17S_OK) {
        return r;
    }
    for (uint32_t o = 0; o < bytes; o += chunk) {
        uint32_t k = bytes - o < chunk ? bytes - o : chunk;
        for (uint32_t i = 0; i < k; i++) {
            buf[i] = frame_byte(tag, o + i);
        }
        double t = F.t_us;
        r = m17a_voice_append(&A, buf, (uint16_t)k);
        if (worst_dev_ms && (F.t_us - t) / 1000.0 > *worst_dev_ms) {
            *worst_dev_ms = (F.t_us - t) / 1000.0;
        }
        if (r != M17S_OK) {
            if (F.powered) {
                m17a_voice_cancel(&A);
            }
            return r;
        }
    }
    uint32_t ms = bytes * 1000u / (codec == M17A_CODEC_1600 ? 200u : 400u);
    return m17a_voice_commit(&A, codec, ms, TG, NULL, M17A_VF_LOCAL, tag);
}

static int clip_ok(uint32_t id, uint32_t bytes, uint32_t tag)
{
    m17m_voice_t v;
    uint32_t n;
    if (m17a_voice_get(&A, id, &v, &n) != M17S_OK || n != bytes || v.msg_id != tag) {
        return 0;
    }
    static uint8_t buf[2048];
    for (uint32_t o = 0; o < bytes; o += sizeof(buf)) {
        uint32_t k = bytes - o < sizeof(buf) ? bytes - o : (uint32_t)sizeof(buf);
        if (m17a_voice_read(&A, id, o, buf, k) != M17S_OK) {
            return 0;
        }
        for (uint32_t i = 0; i < k; i++) {
            if (buf[i] != frame_byte(tag, o + i)) {
                return 0;
            }
        }
    }
    return 1;
}

static void run_voice(void)
{
    static const uint32_t AREAS[] = { 64, 128, 256, 512, 1024 };
    static const uint32_t SECS[] = { 5, 10, 15, 30, 60 };
    static const uint32_t CHUNKS[] = { 256, 1024, 2048 };
    double t0 = now_s();
    if (J) {
        fprintf(J, "{\"schema\":\"m17b-voice/1\",\"label\":\"SIMULATION\",\"bytes_per_second\":{\"1600\":200,\"3200\":400},"
                   "\"bytes_source\":\"research/audio-lab/results/storage.md (encoder frame counts x frame bytes)\",");
        fprintf(J, "\"overhead\":[");
    }
    /* overhead per clip by chunk size */
    printf("voice: flash bytes per clip (record overhead) by append size\n");
    int first = 1;
    for (int ci = 0; ci < 2; ci++) {
        uint32_t bps = ci ? 400u : 200u;
        for (size_t si = 0; si < 5; si++) {
            for (size_t ki = 0; ki < 3; ki++) {
                flash_open(256, 3, false);
                uint32_t bytes = SECS[si] * bps, id;
                uint32_t live0 = S.live_total;
                int r = record(bytes, CHUNKS[ki], ci ? M17A_CODEC_3200 : M17A_CODEC_1600, &id, 1, NULL);
                REQUIRE(r == M17S_OK, "record");
                uint32_t flash = S.live_total - live0;
                double ov = 100.0 * (flash - bytes) / bytes;
                printf("  %4s %2us %5u B, append %4u B: flash %6u B, overhead %5.1f%%\n", ci ? "3200" : "1600",
                       SECS[si], bytes, CHUNKS[ki], flash, ov);
                if (J) {
                    fprintf(J, "%s{\"codec\":%s,\"seconds\":%u,\"payload\":%u,\"append\":%u,\"flash\":%u,\"overhead_pct\":%.2f}",
                            first ? "" : ",", ci ? "3200" : "1600", SECS[si], bytes, CHUNKS[ki], flash, ov);
                }
                first = 0;
            }
        }
    }
    /* capacity: clips that fit, whole area for voice (no quota), 1024-byte appends */
    if (J) {
        fprintf(J, "],\"capacity\":[");
    }
    printf("voice: clips that fit (area used only for voice, 1 KiB appends; and with the default 35%% voice quota)\n");
    first = 1;
    for (size_t ai = 0; ai < 5; ai++) {
        for (int ci = 0; ci < 2; ci++) {
            for (size_t si = 0; si < 5; si++) {
                uint32_t bps = ci ? 400u : 200u, bytes = SECS[si] * bps;
                int fit[2];
                for (int q = 0; q < 2; q++) {
                    flash_open(AREAS[ai], 5, q == 1);
                    int n = 0;
                    for (;;) {
                        uint32_t id;
                        if (record(bytes, 1024, ci ? M17A_CODEC_3200 : M17A_CODEC_1600, &id, (uint32_t)n + 1u, NULL) !=
                            M17S_OK) {
                            break;
                        }
                        n++;
                    }
                    fit[q] = n;
                }
                REQUIRE(m17s_check(&S) == 0, "check");
                printf("  %4u KiB %4s %2us: %4d clips (%5.1f min); with quota %4d\n", AREAS[ai], ci ? "3200" : "1600",
                       SECS[si], fit[0], fit[0] * SECS[si] / 60.0, fit[1]);
                if (J) {
                    fprintf(J, "%s{\"kib\":%u,\"codec\":%s,\"seconds\":%u,\"clips\":%d,\"clips_with_quota\":%d,\"minutes\":%.2f}",
                            first ? "" : ",", AREAS[ai], ci ? "3200" : "1600", SECS[si], fit[0], fit[1],
                            fit[0] * SECS[si] / 60.0);
                }
                first = 0;
            }
        }
    }
    /* interrupted recording: cut at every device operation of a 15 s @1600 clip, 3 older clips present */
    uint32_t cuts = 0, bad = 0, gone = 0, kept = 0;
    flash_open(128, 7, true);
    uint32_t old[3];
    for (int i = 0; i < 3; i++) {
        REQUIRE(record(2000, 256, M17A_CODEC_1600, &old[i], 100u + (uint32_t)i, NULL) == M17S_OK, "old");
    }
    size_t memsz = (size_t)F.sector_size * F.sector_count;
    uint8_t *base = malloc(memsz);
    memcpy(base, F.mem, memsz);
    uint64_t n0 = F.progs + F.erases;
    uint32_t nid;
    REQUIRE(record(3000, 256, M17A_CODEC_1600, &nid, 200, NULL) == M17S_OK, "probe");
    uint64_t nops = F.progs + F.erases - n0;
    for (uint64_t k = 0; k < nops; k++) {
        for (int mode = 0; mode < 2; mode++) {
            memcpy(F.mem, base, memsz);
            reboot();
            m17s_sim_cut_after(&F, (int64_t)k, mode ? M17S_CUT_SCATTER : M17S_CUT_PREFIX);
            record(3000, 256, M17A_CODEC_1600, &nid, 200, NULL);
            cuts++;
            int ok = reboot() == M17S_OK && m17s_check(&S) == 0;
            for (int i = 0; i < 3; i++) {
                ok &= clip_ok(old[i], 2000, 100u + (uint32_t)i);
            }
            uint32_t ids[8];
            int nl = m17a_voice_list(&A, ids, 8);
            if (nl == 3) {
                gone++;
            } else if (nl == 4 && clip_ok(ids[0], 3000, 200)) {
                kept++;
            } else {
                ok = 0;
            }
            bad += !ok;
        }
    }
    REQUIRE(bad == 0, "interrupted recording: %u bad", bad);
    printf("voice: interrupted 15 s recording: %u cuts over %llu device ops: clip absent %u, complete %u, other %u\n",
           cuts, (unsigned long long)nops, gone, kept, bad);
    /* cancellation, independent deletion, retention with favorites, fragmentation */
    memcpy(F.mem, base, memsz);
    reboot();
    free(base);
    uint32_t free0 = m17s_free_bytes(&S), cid;
    m17a_voice_begin(&A, &cid);
    uint8_t fr[1024] = { 0 };
    for (int i = 0; i < 5; i++) {
        m17a_voice_append(&A, fr, sizeof(fr));
    }
    m17a_voice_cancel(&A);
    uint32_t free1 = m17s_free_bytes(&S);
    uint32_t ids[64];
    REQUIRE(m17a_voice_list(&A, ids, 64) == 3, "cancel leaves nothing");
    REQUIRE(free1 == free0, "cancel releases the accounted space (%u vs %u)", free1, free0);
    flash_open(256, 9, true);
    uint32_t cl[20], len[20];
    for (int i = 0; i < 20; i++) {
        len[i] = (1u + rn(15)) * 200u;
        REQUIRE(record(len[i], 1024, M17A_CODEC_1600, &cl[i], 300u + (uint32_t)i, NULL) == M17S_OK, "rec");
    }
    for (int i = 0; i < 20; i += 2) {
        REQUIRE(m17a_voice_del(&A, cl[i]) == M17S_OK, "del");
    }
    reboot();
    int indep = 1;
    for (int i = 1; i < 20; i += 2) {
        indep &= clip_ok(cl[i], len[i], 300u + (uint32_t)i);
    }
    REQUIRE(indep, "independent deletion");
    /* retention: fill the voice quota with 30 s clips, every 4th a favorite */
    uint32_t quota = CATS[1].quota, recorded = 0, favs = 0, ret0 = A.m.retention_deleted;
    uint32_t favid[64];
    for (int i = 0; i < 60; i++) {
        uint32_t id;
        if (m17a_voice_make_room(&A, m17s_rec_size(&S, 1024) * 6u + 64u, quota) != M17S_OK) {
            break;
        }
        if (record(6000, 1024, M17A_CODEC_1600, &id, 400u + (uint32_t)i, NULL) != M17S_OK) {
            break;
        }
        recorded++;
        if (i % 4 == 0 && favs < 64) {
            m17a_voice_set_flags(&A, id, M17A_VF_FAVORITE, 0);
            favid[favs++] = id;
        }
    }
    int favs_ok = 1;
    for (uint32_t i = 0; i < favs; i++) {
        m17m_voice_t v;
        uint32_t b;
        favs_ok &= m17a_voice_get(&A, favid[i], &v, &b) == M17S_OK;
    }
    uint32_t ret_deleted = A.m.retention_deleted - ret0;   /* before flash_open below resets the model */
    printf("voice: retention: %u clips of 30 s recorded into a %u B quota, %u deleted oldest-first, %u favorites %s\n",
           recorded, quota, ret_deleted, favs, favs_ok ? "all kept" : "LOST");
    REQUIRE(favs_ok, "favorites kept");
    /* fragmentation: text and voice interleaved, every other clip deleted, then one 60 s @3200 clip */
    flash_open(96, 11, false);
    uint32_t mid;
    for (int i = 0; i < 12; i++) {
        uint32_t id;
        record(4000, 1024, M17A_CODEC_1600, &id, 500u + (uint32_t)i, NULL);
        if (i % 2) {
            m17a_voice_del(&A, id);
        }
        for (int k = 0; k < 6; k++) {
            {
                const char *t = "שלום עולם 73 de 4X1ABC";
                m17a_msg_rx(&A, "4X1ABC", (const uint8_t *)t, (uint16_t)strlen(t), M17A_ENC_UTF8, TG, &mid);
            }
        }
    }
    double worst = 0;
    uint32_t gc0 = S.st.gc_runs, big;
    int r60 = record(24000, 1024, M17A_CODEC_3200, &big, 600, &worst);
    REQUIRE(r60 == M17S_OK && clip_ok(big, 24000, 600), "60 s clip after fragmentation (%d)", r60);
    printf("voice: fragmented 96 KiB store: 60 s @3200 recorded: %s, GC runs %u, worst append %.1f ms (est.; one 1 KiB "
           "append is 2.56 s of 3200 audio)\n",
           r60 == M17S_OK ? "yes" : "no", S.st.gc_runs - gc0, worst);
    if (J) {
        fprintf(J,
                "],\"interrupted\":{\"cuts\":%u,\"device_ops\":%llu,\"absent\":%u,\"complete\":%u,\"bad\":%u},"
                "\"cancel_releases_space\":%s,\"independent_deletion\":%s,\"retention\":{\"recorded\":%u,\"deleted\":%u,"
                "\"favorites\":%u,\"favorites_kept\":%s},\"fragmentation\":{\"ok\":%s,\"gc_runs\":%u,"
                "\"worst_append_ms\":%.2f},\"seconds\":%.1f,\"failures\":%d}\n",
                cuts, (unsigned long long)nops, gone, kept, bad, free1 == free0 ? "true" : "false",
                indep ? "true" : "false", recorded, ret_deleted, favs, favs_ok ? "true" : "false",
                r60 == M17S_OK ? "true" : "false", S.st.gc_runs - gc0, worst, now_s() - t0, fails);
    }
    printf("voice: %s (%d failures), %.1f s\n", fails ? "FAIL" : "PASS", fails, now_s() - t0);
}

/* ================================================================================================================ */
/* 18B.7 endurance                                                                                                   */
/* ================================================================================================================ */
#define MAXID 1200000u
typedef struct {
    uint32_t crc, conv;
    uint16_t len;
    uint8_t present, fav, out, legacy;
} smsg_t;
typedef struct {
    uint32_t len, tag;
    uint8_t present, fav;
} svoice_t;

static smsg_t *SM;
static svoice_t *SV;
/* candidate voice ids for verify_part: every id present in the shadow or live in the store. Visiting only these (in
 * ascending order) gives the same result as visiting every id ever issued, which made long runs quadratic: each
 * voice recording re-verified all earlier clip ids with an area scan each. */
#define VCAND_MAX 8192u
static uint32_t VCAND[VCAND_MAX], nvcand;
static int vcand_cb(void *ctx, const m17s_info_t *in)
{
    (void)ctx;
    if (nvcand < VCAND_MAX) {
        VCAND[nvcand++] = in->id;
    }
    return 0;
}
static int u32_cmp(const void *a, const void *b)
{
    uint32_t x = *(const uint32_t *)a, y = *(const uint32_t *)b;
    return x < y ? -1 : x > y;
}
/* ids present in the shadow, for O(1) picks and verification over live ids only (a scan over every id ever issued
 * made long runs quadratic and let picks miss once most ids were deleted) */
static uint32_t *LIVE, *LPOS, nlive;
static int pick_legacy;
static void live_set(uint32_t id, bool on)
{
    if (on && !LPOS[id]) {
        LIVE[nlive++] = id;
        LPOS[id] = nlive;
    } else if (!on && LPOS[id]) {
        uint32_t j = LPOS[id] - 1u, last = LIVE[--nlive];
        LIVE[j] = last;
        LPOS[last] = j + 1u;
        LPOS[id] = 0;
    }
    SM[id].present = on;
}
static const char *PEERS[8] = { "4X1ABC", "4Z5XYZ", "OH2CCC", "DL1AAA", "4X6TT", "W1AW", "JA1ZZZ", "VK2XX" };

/* Text edge cases: Hebrew with niqqud, RLM/LRM marks, ZWJ emoji, mixed digits, max length, half characters */
static const char *EDGE[] = {
    "שָׁלוֹם", "\xE2\x80\x8F" "73 de 4X1ABC" "\xE2\x80\x8E", "QSL \xF0\x9F\x91\xA8\xE2\x80\x8D\xF0\x9F\x92\xBB ok",
    "ב-10:30 על 438.500", "(עברית) [English] {123}", "א", "\xEF\xBB\xBF" "BOM first", "tab\there",
};

static uint16_t make_text(uint8_t *out, uint32_t *crc, uint8_t *enc)
{
    uint32_t p = rn(100);
    uint16_t n = 0;
    *enc = M17A_ENC_UTF8;
    if (p < 15) {
        const char *e = EDGE[rn(sizeof(EDGE) / sizeof(EDGE[0]))];
        n = (uint16_t)strlen(e);
        memcpy(out, e, n);
    } else if (p < 20) {
        n = 255;   /* the maximum, Hebrew letters (2 bytes) and a last ASCII byte */
        for (int i = 0; i < 254; i += 2) {
            out[i] = 0xD7;
            out[i + 1] = (uint8_t)(0x90 + rn(27));
        }
        out[254] = '!';
    } else if (p < 23) {
        n = (uint16_t)(5 + rn(40));   /* invalid UTF-8 from the air */
        for (int i = 0; i < n; i++) {
            out[i] = (uint8_t)rnd();
        }
        *enc = M17A_ENC_M17_SMS;
    } else if (p < 25) {
        n = (uint16_t)(3 + rn(30));   /* legacy ISO-8859-8 */
        for (int i = 0; i < n; i++) {
            out[i] = rn(2) ? (uint8_t)(0xE0 + rn(27)) : (uint8_t)(0x20 + rn(90));
        }
        *enc = M17A_ENC_ISO8859_8;
    } else {
        static const char *W[] = { "שלום", "מה", "נשמע", "בדרך", "הביתה", "QSL", "73", "on", "my", "way", "ממסר",
                                   "438.500", "תודה", "מחר", "CQ", "de", "4X1ABC" };
        uint32_t want = 10 + rn(p < 80 ? 60 : 200);
        while (n < want) {
            const char *w = W[rn(sizeof(W) / sizeof(W[0]))];
            size_t l = strlen(w);
            if (n + l + 1 > 255) {
                break;
            }
            if (n) {
                out[n++] = ' ';
            }
            memcpy(out + n, w, l);
            n = (uint16_t)(n + l);
        }
    }
    *crc = m17s_crc32(0, out, n);
    return n;
}

typedef struct {
    uint64_t ops, restarts, cuts, cut_in_mount, verifies, mismatches, phantoms, lost, fav_lost, retention_msgs,
        retention_voice, migrations, migrated, quota_full, full_cycles, voice_rec, voice_del, rx, tx, del, convdel,
        markread, fav, draft, prefs, errors, hebrew_edge, ok_old, ok_new, retention_order;
} est_t;
static est_t E;
static uint64_t bytes_user;

/* compare the store with the shadow. inflight_msg/voice: ids whose state may be old or new (then re-synced);
 * conv_inflight: a conversation whose messages may each be old or new or gone (delete) or read (mark read) */
static uint32_t if_msg, if_voice, if_conv;
static uint32_t if_newcrc;
static int if_kind;   /* 0 none, 1 rx/tx, 2 msg delete, 3 fav, 4 conv delete, 5 mark read, 6 voice rec, 7 voice del, 8 retention allowed */

typedef struct {
    uint32_t seen_max;
    uint64_t bad;
} vctx_t;

static int verify_msgs_cb(void *ctx, const m17s_info_t *in)
{
    vctx_t *c = (vctx_t *)ctx;
    (void)c;
    if (in->id >= MAXID) {
        E.phantoms++;
        return 0;
    }
    smsg_t *sm = &SM[in->id];
    m17m_msg_t m;
    if (m17a_msg_get(&A, in->id, &m) != M17S_OK) {
        E.mismatches++;
        return 0;
    }
    uint8_t enc, raw[300];
    uint16_t rl;
    uint32_t crc = 0;
    if (m17a_msg_raw(&A, in->id, &enc, raw, sizeof(raw), &rl) == M17S_OK) {
        crc = m17s_crc32(0, raw, rl);
    }
    bool inflight = (if_kind == 1 && in->id == if_msg) || (if_kind == 4 && m.conv == if_conv) ||
                    (if_kind == 5 && m.conv == if_conv) || ((if_kind == 2 || if_kind == 3) && in->id == if_msg);
    if (!sm->present) {
        if (inflight && if_kind == 1 && crc == if_newcrc) {
            live_set(in->id, true);
            sm->len = 1;   /* seen in this pass */
            sm->crc = crc;
            sm->conv = m.conv;
            sm->out = (m.flags & M17M_F_OUT) != 0;
            E.ok_new++;
            return 0;
        }
        E.phantoms++;
        if (getenv("M17B_DEBUG") && E.phantoms < 4) {
            fprintf(stderr, "phantom msg %u conv %u flags %02x kind %d if_msg %u next %u\n", in->id, m.conv, m.flags,
                    if_kind, if_msg, A.m.next_id);
        }
        return 0;
    }
    if (crc != sm->crc || m.conv != sm->conv) {
        E.mismatches++;
        return 0;
    }
    bool fav = (m.flags & M17M_F_FAVORITE) != 0;
    if (fav != sm->fav) {
        if (inflight && if_kind == 3) {
            sm->fav = fav;   /* the new state */
        } else {
            E.mismatches++;
        }
    }
    sm->len = 1;   /* mark seen in this pass */
    return 0;
}

/* every on-flash header of (type, id), whatever its state: address, seq, commit and obsolete units */
static void dump_copies(const char *what, uint8_t type, uint32_t id)
{
    fprintf(stderr, "%s: copies of type %02x id %u\n", what, type, id);
    for (uint32_t sct = 0; sct < F.sector_count; sct++) {
        for (uint32_t o = 24; o + 24 <= F.sector_size; o += 4) {
            const uint8_t *h = F.mem + sct * F.sector_size + o;
            if (h[0] != 0x5A || h[1] != 0xC3 || h[2] != type) {
                continue;
            }
            uint32_t rid = (uint32_t)h[4] | (uint32_t)h[5] << 8 | (uint32_t)h[6] << 16 | (uint32_t)h[7] << 24;
            if (rid != id || m17s_crc32(0, h, 20) != ((uint32_t)h[20] | (uint32_t)h[21] << 8 | (uint32_t)h[22] << 16 |
                                                       (uint32_t)h[23] << 24)) {
                continue;
            }
            uint32_t seq = (uint32_t)h[8] | (uint32_t)h[9] << 8 | (uint32_t)h[10] << 16 | (uint32_t)h[11] << 24;
            uint16_t len = (uint16_t)(h[12] | h[13] << 8);
            uint32_t cu = S.cu ? S.cu : 4;
            const uint8_t *u = h + 24 + ((len + 3u) & ~3u);
            fprintf(stderr, "  sec %u off %u seq %u len %u flags %02x commit %02x%02x%02x%02x obsolete %02x%02x%02x%02x\n",
                    sct, o, seq, len, h[14], u[0], u[1], u[2], u[3], u[cu], u[cu + 1], u[cu + 2], u[cu + 3]);
        }
    }
}

static void dump_secs(const char *what)
{
    fprintf(stderr, "%s: head %u nfree %u room-ish woff %u live_total %u\n", what, S.head, S.nfree, S.sec[S.head].woff,
            S.live_total);
    for (uint32_t q = 0; q < F.sector_count; q++) {
        fprintf(stderr, "  sec %2u state %u live %5u woff %5u erase %u\n", q, S.sec[q].state, S.sec[q].live,
                S.sec[q].woff, S.sec[q].erase);
    }
}

static void verify_part(bool msgs, bool voice)
{
    E.verifies += msgs;
    vctx_t c = { 0, 0 };
    for (uint32_t j = 0; j < nlive; j++) {
        SM[LIVE[j]].len = 0;
    }
    if (msgs) {
        m17s_iter(&S, M17M_T_MSG, verify_msgs_cb, &c);
    }
    /* retention deletes the oldest non-favorite first: anything taken as retention must be older than every
     * non-favorite message still in the store, or a lost message is being excused as retention */
    uint32_t ret_max = 0, keep_min = 0xFFFFFFFFu;
    /* backwards: live_set(i, false) moves the last entry into slot j, which was already visited */
    for (uint32_t j = nlive; msgs && j-- > 0;) {
        uint32_t i = LIVE[j];
        if (SM[i].present && SM[i].len && !SM[i].fav && i < keep_min) {
            keep_min = i;
        }
        if (!SM[i].present || SM[i].len) {
            continue;
        }
        /* in the shadow, not in the store */
        bool inflight = ((if_kind == 2) && i == if_msg) || (if_kind == 4 && SM[i].conv == if_conv);
        if (inflight) {
            live_set(i, false);
            continue;
        }
        if (!SM[i].fav && (if_kind == 8 || if_kind == 1)) {
            live_set(i, false);   /* retention of the oldest non-favorite */
            E.retention_msgs++;
            ret_max = i > ret_max ? i : ret_max;
            continue;
        }
        if (SM[i].fav) {
            E.fav_lost++;
        }
        if (getenv("M17B_DEBUG") && E.lost < 6) {
            fprintf(stderr, "op %llu lost msg %u (conv %u fav %d legacy %d out %d) kind %d retention %u next %u\n", (unsigned long long)cur_op, i, SM[i].conv,
                    SM[i].fav, SM[i].legacy, SM[i].out, if_kind, A.m.retention_deleted, A.m.next_id);
        }
        E.lost++;
        live_set(i, false);
    }
    if (ret_max && keep_min != 0xFFFFFFFFu && ret_max > keep_min) {
        E.retention_order++;
        if (getenv("M17B_DEBUG")) {
            fprintf(stderr, "op %llu: message %u taken as retention while the older non-favorite %u is still kept\n",
                    (unsigned long long)cur_op, ret_max, keep_min);
        }
    }
    /* voice */
    nvcand = 0;
    if (voice) {
        uint32_t lim = A.next_voice + 2u < MAXID / 8u ? A.next_voice + 2u : MAXID / 8u;
        m17s_iter(&S, M17M_T_VOICE, vcand_cb, NULL);
        for (uint32_t j = 0; j < nvcand;) {   /* keep only the range the full scan visited */
            if (VCAND[j] < 1u || VCAND[j] >= lim) {
                VCAND[j] = VCAND[--nvcand];
            } else {
                j++;
            }
        }
        for (uint32_t i = 1; i < lim; i++) {   /* RAM only: cheap */
            if (SV[i].present && nvcand < VCAND_MAX) {
                VCAND[nvcand++] = i;
            }
        }
        REQUIRE(nvcand < VCAND_MAX, "voice candidate list full");
        qsort(VCAND, nvcand, sizeof(VCAND[0]), u32_cmp);
    }
    for (uint32_t k = 0; voice && k < nvcand; k++) {
        uint32_t i = VCAND[k];
        if (k && VCAND[k - 1u] == i) {
            continue;
        }
        svoice_t *v = &SV[i];
        if (!v->present) {
            m17m_voice_t mv;
            uint32_t b;
            if (m17a_voice_get(&A, i, &mv, &b) == M17S_OK) {
                if (if_kind == 6 && i == if_voice && clip_ok(i, b, mv.msg_id)) {
                    v->present = 1;
                    v->len = b;
                    v->tag = mv.msg_id;
                } else {
                    E.phantoms++;
                }
            }
            continue;
        }
        m17m_voice_t mv;
        uint32_t b;
        int r = m17a_voice_get(&A, i, &mv, &b);
        if (r == M17S_ERR_NOENT) {
            if ((if_kind == 7 && i == if_voice) || (!v->fav && if_kind == 6)) {
                if (!(if_kind == 7 && i == if_voice)) {
                    E.retention_voice++;
                }
                v->present = 0;
                continue;
            }
            E.lost++;
            E.fav_lost += v->fav;
            v->present = 0;
            continue;
        }
        if (r != M17S_OK || b != v->len || !clip_ok(i, v->len, v->tag)) {
            E.mismatches++;
        }
    }
    if (msgs && m17s_check(&S) != 0) {
        E.mismatches++;
    }
}

static void verify_all(void) { verify_part(true, true); }

static uint32_t pick_present(void)
{
    if (A.m.next_id <= 1) {
        return 0;
    }
    if (pick_legacy) {   /* the original pick: misses once most ids are deleted */
        for (int t = 0; t < 8; t++) {
            uint32_t id = 1 + rn(A.m.next_id - 1);
            if (id < MAXID && SM[id].present) {
                return id;
            }
        }
        return 0;
    }
    return nlive ? LIVE[rn(nlive)] : 0;
}

static int do_endurance_op(uint64_t i)
{
    uint32_t p = rn(1000);
    int r = M17S_OK;
    if_kind = 0;
    if (p < 330) {   /* receive */
        uint8_t txt[260], enc;
        uint32_t crc, id;
        uint16_t n = make_text(txt, &crc, &enc);
        int pi = (int)rn(8);
        if_kind = 1;
        if_msg = A.m.next_id;
        if_newcrc = crc;
        uint32_t ret0 = A.m.retention_deleted;
        r = m17a_msg_rx(&A, PEERS[pi], txt, n, enc, (i % 7) ? TG : M17A_TIME_UNKNOWN, &id);
        if (r == M17S_OK) {
            E.rx++;
            E.hebrew_edge += n == 255 || enc != M17A_ENC_UTF8;
            bytes_user += n;
            if (id < MAXID) {
                SM[id] = (smsg_t){ crc, 0, 0, 1, 0, 0, 0 };
                live_set(id, true);
                m17m_msg_t m;
                if (m17a_msg_get(&A, id, &m) == M17S_OK) {
                    SM[id].conv = m.conv;
                }
            }
            if (A.m.retention_deleted != ret0) {
                if_kind = 8;
                if (F.powered) {
                    verify_all();
                }   /* re-sync: the oldest non-favorites went */
                E.quota_full++;
            }
        }
    } else if (p < 420) {   /* send (created PENDING; the store never sends) */
        uint8_t txt[260], enc;
        uint32_t crc, id;
        uint16_t n;
        do {
            n = make_text(txt, &crc, &enc);
        } while (enc != M17A_ENC_UTF8);
        txt[n] = 0;
        if_kind = 1;
        if_msg = A.m.next_id;
        if_newcrc = crc;
        uint32_t ret0 = A.m.retention_deleted;
        r = m17a_msg_tx(&A, PEERS[rn(8)], (const char *)txt, TG, &id);
        if (r == M17S_OK) {
            E.tx++;
            bytes_user += n;
            if (id < MAXID) {
                SM[id] = (smsg_t){ crc, 0, 0, 1, 0, 1, 0 };
                live_set(id, true);
                m17m_msg_t m;
                if (m17a_msg_get(&A, id, &m) == M17S_OK) {
                    SM[id].conv = m.conv;
                }
            }
            if (A.m.retention_deleted != ret0) {
                if_kind = 8;
                if (F.powered) {
                    verify_all();
                }
                E.quota_full++;
            }
        }
    } else if (p < 500) {   /* favorite toggle */
        uint32_t id = pick_present();
        if (id) {
            if_kind = 3;
            if_msg = id;
            bool on = !SM[id].fav;
            r = m17a_msg_favorite(&A, id, on);
            if (r == M17S_OK) {
                SM[id].fav = on;
                E.fav++;
            }
        }
    } else if (p < 560) {   /* mark a conversation read */
        uint32_t conv;
        if (m17a_conv_for_peer(&A, PEERS[rn(8)], false, &conv) == M17S_OK) {
            if_kind = 5;
            if_conv = conv;
            r = m17a_conv_mark_read(&A, conv);
            E.markread += r == M17S_OK;
        }
    } else if (p < 650) {   /* delete a message */
        uint32_t id = pick_present();
        if (id) {
            if_kind = 2;
            if_msg = id;
            r = m17a_msg_del(&A, id);
            if (r == M17S_OK) {
                live_set(id, false);
                E.del++;
            }
        }
    } else if (p < 665) {   /* delete a conversation */
        uint32_t conv;
        if (m17a_conv_for_peer(&A, PEERS[rn(8)], false, &conv) == M17S_OK) {
            if_kind = 4;
            if_conv = conv;
            r = m17a_conv_del(&A, conv);
            if (r == M17S_OK) {
                E.convdel++;
                if (F.powered) {
                    verify_all();
                }   /* drop the conversation's messages from the shadow */
            }
        }
    } else if (p < 715) {   /* draft */
        uint32_t conv;
        if (m17a_conv_for_peer(&A, PEERS[rn(8)], true, &conv) == M17S_OK) {
            r = m17a_draft_put(&A, conv, rn(2) ? "טיוטה: לחזור ל-4X1ABC אחרי 18:00" : "draft: QSY 145.500");
            E.draft += r == M17S_OK;
            r = r == M17S_ERR_QUOTA ? M17S_OK : r;
        }
    } else if (p < 735) {   /* preferences */
        m17a_prefs_t pr;
        m17a_prefs_load(&A, &pr);
        pr.language = (uint8_t)rn(2);
        pr.volume = (uint8_t)rn(16);
        pr.rec_codec = (uint8_t)rn(2);
        r = m17a_prefs_save(&A, &pr);
        E.prefs += r == M17S_OK;
    } else if (p < 815) {   /* record a voice clip with retention */
        uint32_t secs = 1 + rn(15), bps = rn(2) ? 400u : 200u, bytes = secs * bps, id;
        uint32_t chunk = rn(2) ? 256u : 1024u;
        uint32_t need = (bytes / chunk + 1u) * m17s_rec_size(&S, (uint16_t)chunk) + 96u;
        if_kind = 6;
        if_voice = A.next_voice;
        r = m17a_voice_make_room(&A, need, CATS[1].quota);
        if (r == M17S_OK) {
            uint32_t tag = (uint32_t)i;
            r = record(bytes, chunk, bps == 400u ? M17A_CODEC_3200 : M17A_CODEC_1600, &id, tag, NULL);
            if (r == M17S_OK && id < MAXID / 8u) {
                SV[id] = (svoice_t){ bytes, tag, 1, 0 };
                E.voice_rec++;
                bytes_user += bytes;
                if (rn(5) == 0 && m17a_voice_set_flags(&A, id, M17A_VF_FAVORITE, 0) == M17S_OK) {
                    SV[id].fav = 1;
                }
            }
        }
        if (F.powered) {
            verify_part(false, true);   /* re-sync voice retention (after a cut the caller reboots and verifies) */
        }
        r = (r == M17S_ERR_QUOTA || r == M17S_ERR_FULL) ? M17S_OK : r;
    } else if (p < 850) {   /* delete a voice clip */
        uint32_t ids[16];
        int n = m17a_voice_list(&A, ids, 16);
        if (n > 0) {
            uint32_t id = ids[rn((uint32_t)n)];
            if_kind = 7;
            if_voice = id;
            r = m17a_voice_del(&A, id);
            if (r == M17S_OK && id < MAXID / 8u) {
                SV[id].present = 0;
                E.voice_del++;
            }
        }
    } else if (p < 860) {   /* a record from an older firmware (version 0), then migration */
        uint8_t b[64];
        memset(b, 0, sizeof(b));
        b[0] = M17M_F_UNREAD;
        b[1] = 0;
        memset(b + 2, 0xFF, 4);
        memcpy(b + 6, "4X1OLD", 6);
        const char *t = "הודעה ישנה v0";
        b[15] = (uint8_t)strlen(t);
        memcpy(b + 16, t, b[15]);
        uint32_t id = A.m.next_id;
        r = m17s_put(&S, M17M_T_MSG, id, 0, b, (uint16_t)(16 + b[15]));
        if (r == M17S_OK) {
            A.m.next_id++;
            if (id < MAXID) {
                SM[id] = (smsg_t){ m17s_crc32(0, t, strlen(t)), 0, 0, 1, 0, 0, 1 };
                live_set(id, true);
            }
        }
        r = (r == M17S_ERR_QUOTA || r == M17S_ERR_FULL) ? M17S_OK : r;
        if (rn(4) == 0) {
            int n = m17m_msg_migrate_all(&A.m);
            E.migrations++;
            if (n > 0) {
                E.migrated += (uint64_t)n;
            }
        }
    } else {   /* reads */
        uint32_t id = pick_present();
        m17m_msg_t m;
        if (id) {
            m17a_msg_get(&A, id, &m);
        }
        uint32_t convs[8];
        m17a_conv_list(&A, convs, 8);
    }
    return r;
}

static uint64_t progress_every = 50000;   /* Phase 25.1: --progress */

static void run_endurance(uint64_t ops, uint64_t restarts, uint64_t cuts, uint32_t kib, uint64_t seed)
{
    rs = seed ? seed : 1;
    SM = calloc(MAXID, sizeof(smsg_t));
    SV = calloc(MAXID / 8u, sizeof(svoice_t));
    LIVE = calloc(MAXID, sizeof(uint32_t));
    LPOS = calloc(MAXID, sizeof(uint32_t));
    nlive = 0;
    flash_open(kib, seed, true);
    memset(&E, 0, sizeof(E));
    double t0 = now_s();
    uint64_t restart_every = restarts ? ops / restarts : 0, cut_every = cuts ? ops / cuts : 0;
    uint64_t user_cap = (uint64_t)(S.limit);
    uint32_t max_nop = 0;
    for (uint64_t i = 1; i <= ops; i++) {
        cur_op = i;
        if (getenv("M17B_WATCH_ID")) {
            static int was = -1;
            m17s_info_t win;
            int now = m17s_find(&S, M17M_T_MSG, (uint32_t)atol(getenv("M17B_WATCH_ID")), &win) == M17S_OK;
            if (now != was) {
                fprintf(stderr, "before op %llu (prev kind %d, cut %d): watched message %s\n", (unsigned long long)i, if_kind, (int)E.cuts,
                        now ? "LIVE" : "gone");
                dump_copies("watch", M17M_T_MSG, (uint32_t)atol(getenv("M17B_WATCH_ID")));
                was = now;
            }
        }
        bool cut = cut_every && i % cut_every == 0;
        if (cut) {
            m17s_sim_cut_after(&F, (int64_t)rn(8), rn(2) ? M17S_CUT_SCATTER : M17S_CUT_PREFIX);
        }
        bool trace = getenv("M17B_TRACE_OP") && (uint64_t)atoll(getenv("M17B_TRACE_OP")) == i;
        if (trace) {
            dump_secs("before");
            if (getenv("M17B_TRACE_ID")) {
                dump_copies("before", M17M_T_MSG, (uint32_t)atol(getenv("M17B_TRACE_ID")));
            }
        }
        int r = do_endurance_op(i);
        if (trace) {
            fprintf(stderr, "op result %d kind %d if_msg %u if_conv %u powered %d progs %llu erases %llu\n", r, if_kind, if_msg, if_conv, F.powered,
                    (unsigned long long)F.progs, (unsigned long long)F.erases);
        }
        if (cut) {
            bool landed = !F.powered;
            m17s_sim_power_on(&F);
            if (landed) {
                E.cuts++;
                if (trace) {
                    fprintf(stderr, "cut mode %d\n", F.cut_mode);
                    if (getenv("M17B_TRACE_ID")) {
                        dump_copies("after cut", M17M_T_MSG, (uint32_t)atol(getenv("M17B_TRACE_ID")));
                    }
                    memset(&S, 0, sizeof(S));
                    fprintf(stderr, "mount after cut: %d\n", m17s_mount(&S, &D, &C));
                    dump_secs("after mount");
                    if (getenv("M17B_TRACE_ID")) {
                        dump_copies("after mount", M17M_T_MSG, (uint32_t)atol(getenv("M17B_TRACE_ID")));
                    }
                }
                /* sometimes the recovery itself is cut too */
                if (rn(10) == 0) {
                    m17s_sim_cut_after(&F, (int64_t)rn(6), M17S_CUT_SCATTER);
                    memset(&S, 0, sizeof(S));
                    m17s_mount(&S, &D, &C);
                    if (!F.powered) {
                        E.cut_in_mount++;
                    }
                    m17s_sim_power_on(&F);
                }
                if (reboot() != M17S_OK) {
                    E.errors++;
                }
                if (S.blob_id) {
                    S.blob_id = 0;
                }
                verify_all();
                if_kind = 0;
                if (restart_every && i % restart_every == 0) {
                    E.restarts++;   /* the scheduled restart: this reboot was it */
                }
                continue;
            }
            /* the cut was planned past the end of the operation: cancel it */
            F.ops_to_cut = -1;
        }
        if (F.powered && r != M17S_OK && r != M17S_ERR_NOENT && r != M17S_ERR_QUOTA) {
            E.errors++;
            if (E.errors <= 5) {
                fprintf(stderr, "op %llu kind %d: %s live %u free %u limit %u msg live %u quota %u\n",
                        (unsigned long long)i, if_kind, m17s_strerror(r), S.live_total, m17s_free_bytes(&S), S.limit,
                        m17s_cat_live(&S, M17M_T_MSG), CATS[0].quota);
                if (getenv("M17B_DEBUG") && E.errors == 1) {
                    for (uint32_t q = 0; q < F.sector_count; q++) {
                        fprintf(stderr, "  sec %2u state %u live %5u erase %u%s\n", q, S.sec[q].state, S.sec[q].live,
                                S.sec[q].erase, q == S.head ? " HEAD" : "");
                    }
                    fprintf(stderr, "  nfree %u blob %u check %d\n", S.nfree, S.blob_id, m17s_check(&S));
                }
            }
        }
        if (restart_every && i % restart_every == 0) {
            E.restarts++;
            if (reboot() != M17S_OK) {
                E.errors++;
            }
            if_kind = 0;
            verify_all();
        }
        if (F.max_page_progs > max_nop) {
            max_nop = F.max_page_progs;
        }
        if (i % progress_every == 0) {
            fprintf(stderr, "  ... %llu ops, %llu restarts, %llu cuts, %.0f s\n", (unsigned long long)i,
                    (unsigned long long)E.restarts, (unsigned long long)E.cuts, now_s() - t0);
        }
    }
    E.ops = ops;
    if_kind = 0;
    reboot();
    verify_all();
    uint32_t emin = 0xFFFFFFFFu, emax = 0;
    double esum = 0;
    for (uint32_t i = 0; i < F.sector_count; i++) {
        emin = F.erase_count[i] < emin ? F.erase_count[i] : emin;
        emax = F.erase_count[i] > emax ? F.erase_count[i] : emax;
        esum += F.erase_count[i];
    }
    E.full_cycles = user_cap ? F.prog_bytes / user_cap : 0;
    double secs = now_s() - t0;
    int ok = E.mismatches == 0 && E.phantoms == 0 && E.lost == 0 && E.fav_lost == 0 && E.errors == 0 &&
             E.retention_order == 0 &&
             F.violations_page + F.violations_align + F.violations_01 == 0;
    printf("endurance %u KiB seed %llu: %llu ops (rx %llu, tx %llu, del %llu, conv del %llu, mark read %llu, fav %llu, "
           "draft %llu, prefs %llu, voice rec %llu / del %llu, v0 records migrated %llu in %llu runs)\n",
           kib, (unsigned long long)seed, (unsigned long long)ops, (unsigned long long)E.rx, (unsigned long long)E.tx,
           (unsigned long long)E.del, (unsigned long long)E.convdel, (unsigned long long)E.markread,
           (unsigned long long)E.fav, (unsigned long long)E.draft, (unsigned long long)E.prefs,
           (unsigned long long)E.voice_rec, (unsigned long long)E.voice_del, (unsigned long long)E.migrated,
           (unsigned long long)E.migrations);
    printf("  restarts %llu, power cuts landed %llu (also in recovery %llu), full verifications %llu\n",
           (unsigned long long)E.restarts, (unsigned long long)E.cuts, (unsigned long long)E.cut_in_mount,
           (unsigned long long)E.verifies);
    printf("  mismatches %llu, phantoms %llu, lost %llu, favorites lost %llu, errors %llu; retention: %llu messages "
           "(out of order %llu), %llu clips; quota-full events %llu\n",
           (unsigned long long)E.mismatches, (unsigned long long)E.phantoms, (unsigned long long)E.lost,
           (unsigned long long)E.fav_lost, (unsigned long long)E.errors, (unsigned long long)E.retention_msgs,
           (unsigned long long)E.retention_order,
           (unsigned long long)E.retention_voice, (unsigned long long)E.quota_full);
    printf("  flash: %.1f full-area rewrites, erases min %u max %u mean %.1f, write amplification %.2f, max programs "
           "per page %u, bytes programmed twice %llu (in %llu programs), sim violations %llu, head moves %u\n",
           (double)F.prog_bytes / (F.sector_size * F.sector_count), emin, emax, esum / F.sector_count,
           bytes_user ? (double)F.prog_bytes / bytes_user : 0.0, max_nop, (unsigned long long)F.reprog_bytes,
           (unsigned long long)F.reprog_ops,
           (unsigned long long)(F.violations_page + F.violations_align + F.violations_01), head_moves_total + S.st.head_moves);
    printf("endurance: %s, %.1f s\n", ok ? "PASS" : "FAIL", secs);
    if (!ok) {
        fails++;
    }
    if (J) {
        fprintf(J,
                "{\"schema\":\"m17b-endurance/1\",\"label\":\"SIMULATION\",\"kib\":%u,\"seed\":%llu,\"ops\":%llu,"
                "\"rx\":%llu,\"tx\":%llu,\"del\":%llu,\"conv_del\":%llu,\"mark_read\":%llu,\"fav\":%llu,\"draft\":%llu,"
                "\"prefs\":%llu,\"voice_rec\":%llu,\"voice_del\":%llu,\"edge_texts\":%llu,\"v0_migrated\":%llu,"
                "\"migration_runs\":%llu,\"restarts\":%llu,\"cuts\":%llu,\"cuts_in_recovery\":%llu,\"verifications\":%llu,"
                "\"mismatches\":%llu,\"phantoms\":%llu,\"lost\":%llu,\"favorites_lost\":%llu,\"errors\":%llu,"
                "\"retention_msgs\":%llu,\"retention_out_of_order\":%llu,\"retention_clips\":%llu,\"quota_full_events\":%llu,\"area_rewrites\":%.2f,"
                "\"erase_min\":%u,\"erase_max\":%u,\"erase_mean\":%.2f,\"write_amplification\":%.3f,"
                "\"max_page_programs\":%u,\"bytes_programmed_twice\":%llu,\"programs_over_programmed_bytes\":%llu,"
                "\"sim_violations\":%llu,\"head_moves\":%u,\"gc_runs\":%u,\"seconds\":%.1f,\"pass\":%s}\n",
                kib, (unsigned long long)seed, (unsigned long long)ops, (unsigned long long)E.rx,
                (unsigned long long)E.tx, (unsigned long long)E.del, (unsigned long long)E.convdel,
                (unsigned long long)E.markread, (unsigned long long)E.fav, (unsigned long long)E.draft,
                (unsigned long long)E.prefs, (unsigned long long)E.voice_rec, (unsigned long long)E.voice_del,
                (unsigned long long)E.hebrew_edge, (unsigned long long)E.migrated, (unsigned long long)E.migrations,
                (unsigned long long)E.restarts, (unsigned long long)E.cuts, (unsigned long long)E.cut_in_mount,
                (unsigned long long)E.verifies, (unsigned long long)E.mismatches, (unsigned long long)E.phantoms,
                (unsigned long long)E.lost, (unsigned long long)E.fav_lost, (unsigned long long)E.errors,
                (unsigned long long)E.retention_msgs, (unsigned long long)E.retention_order,
                (unsigned long long)E.retention_voice, (unsigned long long)E.quota_full, (double)F.prog_bytes / (F.sector_size * F.sector_count), emin, emax,
                esum / F.sector_count, bytes_user ? (double)F.prog_bytes / bytes_user : 0.0, max_nop,
                (unsigned long long)F.reprog_bytes, (unsigned long long)F.reprog_ops,
                (unsigned long long)(F.violations_page + F.violations_align + F.violations_01), head_moves_total + S.st.head_moves, S.st.gc_runs, secs,
                ok ? "true" : "false");
    }
    free(SM);
    free(SV);
    free(LIVE);
    free(LPOS);
}

/* ================================================================================================================ */
/* 18B.7 malformed metadata with valid checksums                                                                     */
/* ================================================================================================================ */
static void put16(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
}
static void put32(uint8_t *p, uint32_t v)
{
    put16(p, v);
    put16(p + 2, v >> 16);
}

/* Rewrite a record header in place with one field changed and a VALID header CRC (an index that lies) */
static void forge_hdr(uint32_t addr, int field, uint32_t val)
{
    uint8_t *h = F.mem + addr;
    switch (field) {
    case 0: put16(h + 12, val); break;           /* len */
    case 1: h[2] = (uint8_t)val; break;          /* type */
    case 2: put32(h + 4, val); break;            /* id */
    case 3: put32(h + 8, val); break;            /* seq */
    case 4: h[14] = (uint8_t)val; break;         /* flags */
    case 5: h[3] = (uint8_t)val; break;          /* ver */
    }
    put32(h + 20, m17s_crc32(0, h, 20));
}

typedef struct {
    const char *name;
    int kind;   /* 0 header field, 1 payload via put, 2 sector header */
    uint8_t type;
    int field;
    uint32_t val;
} corrupt_t;

static void populate(uint32_t *msgs, int *nmsgs, uint32_t *clip)
{
    flash_open(64, 21, true);
    *nmsgs = 0;
    for (int i = 0; i < 30; i++) {
        uint32_t id;
        char t[64];
        snprintf(t, sizeof(t), "הודעה %d מ-4X1ABC", i);
        if (m17a_msg_rx(&A, i % 3 ? "4X1ABC" : "4Z5XYZ", (const uint8_t *)t, (uint16_t)strlen(t),
                        i % 5 ? M17A_ENC_UTF8 : M17A_ENC_M17_SMS, TG, &id) == M17S_OK) {
            msgs[(*nmsgs)++] = id;
        }
    }
    uint32_t conv;
    m17a_conv_for_peer(&A, "4X1ABC", false, &conv);
    m17a_draft_put(&A, conv, "טיוטה");
    m17a_prefs_t p;
    m17a_prefs_default(&p);
    p.language = 1;
    m17a_prefs_save(&A, &p);
    record(3000, 256, M17A_CODEC_1600, clip, 77, NULL);
}

/* the application touches everything; nothing may crash, loop or read out of bounds (ASan) */
static int app_sweep(void)
{
    int readable = 0;
    uint32_t ids[64];
    int n = m17m_msg_list(&A.m, 0, ids, 64);
    for (int i = 0; i < n; i++) {
        m17m_msg_t m;
        uint8_t enc, raw[300];
        uint16_t rl;
        if (m17a_msg_get(&A, ids[i], &m) == M17S_OK && m17m_utf8_valid(m.text, m.text_len)) {
            readable++;
        }
        m17a_msg_raw(&A, ids[i], &enc, raw, sizeof(raw), &rl);
    }
    uint32_t convs[16];
    int nc = m17a_conv_list(&A, convs, 16);
    for (int i = 0; i < nc; i++) {
        char txt[300];
        m17a_draft_get(&A, convs[i], txt, sizeof(txt));
        uint32_t u, l;
        m17a_conv_get(&A, convs[i], NULL, NULL, &u, &l);
    }
    m17a_prefs_t p;
    m17a_prefs_load(&A, &p);
    uint32_t v[8];
    int nv = m17a_voice_list(&A, v, 8);
    for (int i = 0; i < nv; i++) {
        m17m_voice_t mv;
        uint32_t b;
        uint8_t buf[512];
        if (m17a_voice_get(&A, v[i], &mv, &b) == M17S_OK) {
            m17a_voice_read(&A, v[i], 0, buf, b < sizeof(buf) ? b : (uint32_t)sizeof(buf));
            m17a_voice_read(&A, v[i], b > 10 ? b - 10 : 0, buf, 10);
            m17a_voice_read(&A, v[i], 0xFFFFFFF0u, buf, 32);   /* out of range: refused */
        }
    }
    m17m_held_count(&A.m);
    return readable;
}

static void run_corrupt(void)
{
    double t0 = now_s();
    const corrupt_t cases[] = {
        { "record len 0xFFFF (past the sector), CRC valid", 0, M17M_T_MSG, 0, 0xFFFF },
        { "record len +4 (payload CRC now covers other bytes)", 0, M17M_T_MSG, 0, 4 },
        { "record len 0", 0, M17M_T_MSG, 0, 0 },
        { "record type changed to CHUNK", 0, M17M_T_MSG, 1, M17S_T_CHUNK },
        { "record id collides with another live message", 0, M17M_T_MSG, 2, 0 },
        { "record seq 0xFFFFFFFF (future)", 0, M17M_T_MSG, 3, 0xFFFFFFFFu },
        { "record flags F_BLOB on a message", 0, M17M_T_MSG, 4, M17S_F_BLOB },
        { "record version 0xFF on a message", 0, M17M_T_MSG, 5, 0xFF },
        { "blob meta: chunk count 0xFFFF", 1, M17M_T_VOICE, 10, 0xFFFF },
        { "blob meta: total 0xFFFFFFFF", 1, M17M_T_VOICE, 11, 0xFFFFFFFFu },
        { "blob meta: 1 byte (shorter than its header)", 1, M17M_T_VOICE, 12, 1 },
        { "chunk owner (ver) changed", 0, M17S_T_CHUNK, 5, M17M_T_MSG },
        { "message payload: peer length 200", 1, M17M_T_MSG, 20, 200 },
        { "message payload: text length past the end", 1, M17M_T_MSG, 21, 250 },
        { "message payload: TLV length past the end", 1, M17M_T_MSG, 22, 9 },
        { "conversation payload: peer length 60", 1, M17M_T_CONV, 30, 60 },
        { "draft payload: text length past the end", 1, M17M_T_DRAFT, 40, 200 },
        { "settings TLV overruns the record", 1, M17M_T_SET, 50, 0 },
        { "original bytes: encoding 99", 1, M17A_T_RAW, 60, 99 },
        { "contract stamp: 7 bytes", 1, M17M_T_META, 70, 7 },
        { "message id floor: 0xFFFFFFFF", 1, M17M_T_META, 71, 0 },
        { "sector header: erase count 0xFFFFFFFF", 2, 0, 80, 0 },
        { "sector header: sequence floor 0xFFFFFFF0", 2, 0, 81, 0 },
        { "sector header: magic broken", 2, 0, 82, 0 },
        { "sector header: sector size field wrong", 2, 0, 83, 0 },
    };
    size_t nc = sizeof(cases) / sizeof(cases[0]);
    if (J) {
        fprintf(J, "{\"schema\":\"m17b-corrupt/1\",\"label\":\"SIMULATION\",\"cases\":[");
    }
    int total_bad = 0;
    for (size_t ci = 0; ci < nc; ci++) {
        const corrupt_t *c = &cases[ci];
        uint32_t msgs[64], clip;
        int nm;
        populate(msgs, &nm, &clip);
        int base_readable = app_sweep();
        uint32_t target = msgs[nm / 2];
        m17s_info_t in;
        bool applied = true;
        if (c->kind == 0) {
            uint8_t t = c->type;
            uint32_t id = t == M17M_T_MSG ? target : (t == M17S_T_CHUNK ? (clip << 8 | 1u) : 1u);
            if (m17s_find(&S, t, id, &in) == M17S_OK) {
                uint32_t v = c->val;
                if (c->field == 0 && c->val == 4) {
                    v = in.len + 4u;
                }
                if (c->field == 2) {
                    v = msgs[nm / 2 + 1];
                }
                forge_hdr(in.addr, c->field, v);
            } else {
                applied = false;
            }
        } else if (c->kind == 1) {
            uint8_t b[300];
            memset(b, 0, sizeof(b));
            int r;
            switch (c->field) {
            case 10: case 11: case 12: {
                /* rewrite the blob meta through the blob API with a forged header in raw flash */
                if (m17s_find(&S, M17M_T_VOICE, clip, &in) == M17S_OK) {
                    uint8_t *p = F.mem + in.addr + 24;
                    uint16_t len = in.len;
                    if (c->field == 10) {
                        put16(p, 0xFFFF);
                    } else if (c->field == 11) {
                        put32(p + 2, 0xFFFFFFFFu);
                    } else {
                        len = 1;
                        forge_hdr(in.addr, 0, 1);
                    }
                    /* recompute the payload CRC so the record is VALID but lies */
                    put32(F.mem + in.addr + 16, m17s_crc32(0, p, len));
                    put32(F.mem + in.addr + 20, m17s_crc32(0, F.mem + in.addr, 20));
                }
                break;
            }
            case 20:
                b[7] = 200;
                r = m17s_put(&S, M17M_T_MSG, target, 1, b, 40);
                applied = r == M17S_OK;
                break;
            case 21:
                b[7] = 3;
                memcpy(b + 8, "4X1", 3);
                b[11] = 250;
                r = m17s_put(&S, M17M_T_MSG, target, 1, b, 20);
                applied = r == M17S_OK;
                break;
            case 22:
                b[7] = 3;
                memcpy(b + 8, "4X1", 3);
                b[11] = 2;
                b[12] = 'h';
                b[13] = 'i';
                b[14] = 1;
                b[15] = 9;   /* TLV of 9 bytes, 2 present */
                r = m17s_put(&S, M17M_T_MSG, target, 1, b, 18);
                applied = r == M17S_OK;
                break;
            case 30:
                b[0] = 60;
                r = m17s_put(&S, M17M_T_CONV, 1, 1, b, 15);
                applied = r == M17S_OK;
                break;
            case 40:
                b[0] = 3;
                memcpy(b + 1, "4X1", 3);
                b[4] = 200;
                r = m17s_put(&S, M17M_T_DRAFT, 1, 1, b, 10);
                applied = r == M17S_OK;
                break;
            case 50:
                b[0] = 1;
                b[1] = 120;
                b[2] = 1;
                r = m17s_put(&S, M17M_T_SET, M17M_G_LANG, 1, b, 6);
                applied = r == M17S_OK;
                break;
            case 60:
                b[0] = 99;
                b[1] = 'x';
                r = m17s_put(&S, M17A_T_RAW, msgs[0], 1, b, 2);
                applied = r == M17S_OK;
                break;
            case 70:
                r = m17s_put(&S, M17M_T_META, M17A_META_STAMP, 1, b, 7);
                applied = r == M17S_OK;
                break;
            case 71:
                memset(b, 0xFF, 4);
                r = m17s_put(&S, M17M_T_META, 1, 1, b, 4);
                applied = r == M17S_OK;
                break;
            }
        } else {
            uint32_t sec = 1;
            uint8_t *h = F.mem + sec * F.sector_size;
            if (c->field == 80) {
                put32(h + 8, 0xFFFFFFFFu);
            } else if (c->field == 81) {
                put32(h + 12, 0xFFFFFFF0u);
            } else if (c->field == 82) {
                h[0] ^= 0x01;
            } else {
                h[6] = 20;
            }
            if (c->field != 82) {
                put32(h + 20, m17s_crc32(0, h, 20));
            }
        }
        /* restart, recover, use everything, write more, restart again */
        uint64_t progs_before = F.prog_bytes;
        int mr = reboot();
        int readable = mr == M17S_OK ? app_sweep() : 0;
        int writes_ok = 0;
        if (mr == M17S_OK) {
            uint32_t id;
            writes_ok = m17a_msg_rx(&A, "4X1ABC", (const uint8_t *)"after", 5, M17A_ENC_UTF8, TG, &id) == M17S_OK;
            for (int k = 0; k < 40; k++) {
                m17s_gc_step(&S);
            }
        }
        int mr2 = reboot();
        int consistent = mr2 == M17S_OK && m17s_check(&S) == 0;
        int readable2 = mr2 == M17S_OK ? app_sweep() : 0;
        int lost = base_readable - readable;   /* messages that became unreadable */
        /* A sector whose header is valid but describes another geometry is not ours: the store must refuse the
         * whole area (FOREIGN), write nothing, and leave every byte as it was. Everything else must mount. */
        int ok;
        if (c->field == 83) {
            ok = mr == M17S_ERR_FOREIGN && !writes_ok && F.prog_bytes == progs_before;
        } else {
            ok = consistent && lost <= 2 && mr == M17S_OK;
        }
        total_bad += !ok;
        printf("  %-55s %s: mount %s, readable %d/%d (after writes %d), write %s, consistent %s\n", c->name,
               ok ? "ok " : "BAD", m17s_strerror(mr), readable, base_readable, readable2, writes_ok ? "ok" : "refused",
               consistent ? "yes" : "NO");
        if (J) {
            fprintf(J, "%s{\"case\":\"%s\",\"applied\":%s,\"mount\":\"%s\",\"readable\":%d,\"readable_before\":%d,"
                       "\"readable_after_writes\":%d,\"write_ok\":%s,\"consistent\":%s,\"ok\":%s}",
                    ci ? "," : "", c->name, applied ? "true" : "false", m17s_strerror(mr), readable, base_readable,
                    readable2, writes_ok ? "true" : "false", consistent ? "true" : "false", ok ? "true" : "false");
        }
    }
    if (total_bad) {
        fails += total_bad;
    }
    printf("corrupt: %zu cases, %d bad, %.1f s\n", nc, total_bad, now_s() - t0);
    if (J) {
        fprintf(J, "],\"bad\":%d,\"seconds\":%.1f}\n", total_bad, now_s() - t0);
    }
}

/* ================================================================================================================ */
/* 18B.6 performance                                                                                                 */
/* ================================================================================================================ */
typedef struct {
    double sum, max;
    uint64_t n;
} lat_t;
static void lat(lat_t *l, double ms)
{
    l->sum += ms;
    l->n++;
    l->max = ms > l->max ? ms : l->max;
}

static void run_perf(void)
{
    static const uint32_t AREAS[] = { 64, 128, 256, 512, 1024 };
    if (J) {
        fprintf(J, "{\"schema\":\"m17b-perf/1\",\"label\":\"SIMULATION (device times ESTIMATED: 21 MHz SPI, 0.7 ms page,"
                   " 45 ms sector erase)\",\"areas\":[");
    }
    printf("perf: per area (device time estimated; 4 KiB sectors; default quotas; text mix of the endurance run)\n");
    for (size_t ai = 0; ai < 5; ai++) {
        uint32_t kib = AREAS[ai];
        rs = 99 + ai;
        flash_open(kib, 31, true);
        lat_t l_add = { 0 }, l_get = { 0 }, l_list = { 0 }, l_gc = { 0 }, l_mount = { 0 }, l_open = { 0 };
        /* fill to the message quota with typical text, then keep going (retention) */
        uint64_t text_bytes = 0;
        uint32_t ids[16];
        for (uint32_t i = 0; i < kib * 6u; i++) {   /* about 1.5x the message quota at typical lengths */
            uint8_t txt[260], enc;
            uint32_t crc, id;
            uint16_t n = make_text(txt, &crc, &enc);
            double t = F.t_us;
            if (m17a_msg_rx(&A, PEERS[rn(8)], txt, n, enc, TG, &id) == M17S_OK) {
                text_bytes += n;
            }
            lat(&l_add, (F.t_us - t) / 1000.0);
        }
        int msgs = m17m_msg_count(&A.m);
        for (int i = 0; i < 200; i++) {
            m17m_msg_t m;
            uint32_t id = A.m.next_id - 1u - rn((uint32_t)msgs);
            double t = F.t_us;
            m17a_msg_get(&A, id, &m);
            lat(&l_get, (F.t_us - t) / 1000.0);
            t = F.t_us;
            m17m_msg_list(&A.m, 0, ids, 16);
            lat(&l_list, (F.t_us - t) / 1000.0);
        }
        for (int i = 0; i < 10; i++) {
            double t = F.t_us;
            memset(&S, 0, sizeof(S));
            m17s_mount(&S, &D, &C);
            lat(&l_mount, (F.t_us - t) / 1000.0);
            t = F.t_us;
            m17a_open(&A, &S);
            lat(&l_open, (F.t_us - t) / 1000.0);
        }
        /* GC: delete a third of the messages, then step */
        for (int i = 0; i < msgs / 3; i++) {
            m17a_msg_del(&A, A.m.next_id - 1u - rn((uint32_t)msgs));
        }
        for (int i = 0; i < 64; i++) {
            double t = F.t_us;
            if (m17s_gc_step(&S) != M17S_OK) {
                break;
            }
            lat(&l_gc, (F.t_us - t) / 1000.0);
        }
        uint32_t live_msg = m17s_cat_live(&S, M17M_T_MSG);
        double eff = 100.0 * (double)text_bytes / (double)F.prog_bytes;
        size_t ram = sizeof(m17s_t) - sizeof(S.sec) + (size_t)(kib / 4u) * sizeof(m17s_sec_t);
        printf("  %4u KiB: %4d msgs; add avg %.2f max %.1f ms; get avg %.1f max %.1f ms; list16 avg %.1f ms; mount %.0f "
               "ms + open %.0f ms; GC step avg %.0f max %.0f ms; index RAM %zu B; text/flash-programmed %.0f%%\n",
               kib, msgs, l_add.sum / l_add.n, l_add.max, l_get.sum / l_get.n, l_get.max, l_list.sum / l_list.n,
               l_mount.sum / l_mount.n, l_open.sum / l_open.n, l_gc.n ? l_gc.sum / l_gc.n : 0, l_gc.max, ram, eff);
        if (J) {
            fprintf(J,
                    "%s{\"kib\":%u,\"messages\":%d,\"msg_live_bytes\":%u,\"add_avg_ms\":%.3f,\"add_max_ms\":%.2f,"
                    "\"get_avg_ms\":%.3f,\"get_max_ms\":%.2f,\"list16_avg_ms\":%.3f,\"mount_ms\":%.1f,\"open_ms\":%.1f,"
                    "\"gc_step_avg_ms\":%.1f,\"gc_step_max_ms\":%.1f,\"index_ram_bytes\":%zu,"
                    "\"text_per_flash_programmed_pct\":%.1f,\"gc_runs\":%u}",
                    ai ? "," : "", kib, msgs, live_msg, l_add.sum / l_add.n, l_add.max, l_get.sum / l_get.n, l_get.max,
                    l_list.sum / l_list.n, l_mount.sum / l_mount.n, l_open.sum / l_open.n,
                    l_gc.n ? l_gc.sum / l_gc.n : 0, l_gc.max, ram, eff, S.st.gc_runs);
        }
    }
    if (J) {
        fprintf(J, "],\"sizeof\":{\"m17s_t_per_sector\":%zu,\"m17s_t_fixed\":%zu,\"m17m_t\":%zu,\"m17a_t\":%zu,"
                   "\"m17m_msg_t\":%zu}}\n",
                sizeof(m17s_sec_t), sizeof(m17s_t) - sizeof(S.sec), sizeof(m17m_t), sizeof(m17a_t),
                sizeof(m17m_msg_t));
    }
}

int main(int argc, char **argv)
{
    /* --progress N: a progress line on stderr every N operations (default 50000; output only, the run is unchanged) */
    const char *mode = argc > 1 ? argv[1] : "voice";
    uint64_t ops = 20000, restarts = 400, cuts = 800, seed = 1;
    uint32_t kib = 128;
    const char *json = NULL;
    for (int i = 2; i < argc; i++) {
        if (!strcmp(argv[i], "--ops") && i + 1 < argc) {
            ops = strtoull(argv[++i], NULL, 10);
        } else if (!strcmp(argv[i], "--restarts") && i + 1 < argc) {
            restarts = strtoull(argv[++i], NULL, 10);
        } else if (!strcmp(argv[i], "--cuts") && i + 1 < argc) {
            cuts = strtoull(argv[++i], NULL, 10);
        } else if (!strcmp(argv[i], "--kib") && i + 1 < argc) {
            kib = (uint32_t)atoi(argv[++i]);
        } else if (!strcmp(argv[i], "--seed") && i + 1 < argc) {
            seed = strtoull(argv[++i], NULL, 10);
        } else if (!strcmp(argv[i], "--pick") && i + 1 < argc) {
            pick_legacy = !strcmp(argv[++i], "legacy");
        } else if (!strcmp(argv[i], "--json") && i + 1 < argc) {
            json = argv[++i];
        } else if (!strcmp(argv[i], "--progress") && i + 1 < argc) {
            progress_every = strtoull(argv[++i], NULL, 10);
            if (progress_every == 0) {
                progress_every = 50000;
            }
        }
    }
    if (json) {
        J = fopen(json, "w");
    }
    if (!strcmp(mode, "voice")) {
        run_voice();
    } else if (!strcmp(mode, "endurance")) {
        run_endurance(ops, restarts, cuts, kib, seed);
    } else if (!strcmp(mode, "corrupt")) {
        run_corrupt();
    } else if (!strcmp(mode, "perf")) {
        run_perf();
    } else {
        fprintf(stderr, "modes: voice | endurance | corrupt | perf\n");
        return 2;
    }
    if (J) {
        fclose(J);
    }
    m17s_sim_free(&F);
    return fails ? 1 : 0;
}
