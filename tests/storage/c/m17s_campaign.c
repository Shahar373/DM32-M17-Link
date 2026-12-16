/* SPDX-License-Identifier: MIT */
/*
 * Phase 18A storage campaigns (SIMULATION on synthetic NOR flash; nothing here touches a device).
 *
 *   m17s_campaign powercut  [--count N] [--seed S] [--json FILE]   interrupted operations against a reference model
 *   m17s_campaign restarts  [--count N] ...                          clean restarts with work in between
 *   m17s_campaign corrupt   [--count N] ...                          single bit flips: isolation of the damage
 *   m17s_campaign ops       [--count N] [--kib K] ...                message workload through the m17m model
 *   m17s_campaign capacity  [--json FILE]                            fill each hypothetical allocation
 *   m17s_campaign scenarios [--json FILE]                            the named simulator scenarios
 *
 * Every run is deterministic for its seed. Results are printed and, with --json, written for the dashboard.
 */
#define _POSIX_C_SOURCE 199309L
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "m17s.h"
#include "m17s_model.h"
#include "m17s_sim.h"

static unsigned char work[4096] __attribute__((aligned(8)));
static m17s_t S;
static m17s_sim_t F;
static m17s_dev_t D;
static m17s_cfg_t C;
static uint64_t rngs = 1;
static FILE *J;

static uint64_t rnd(void)
{
    rngs ^= rngs >> 12;
    rngs ^= rngs << 25;
    rngs ^= rngs >> 27;
    return rngs * 0x2545F4914F6CDD1DULL;
}
static uint32_t rn(uint32_t n) { return n ? (uint32_t)(rnd() % n) : 0; }
static double now_us(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (double)t.tv_sec * 1e6 + (double)t.tv_nsec / 1e3;
}

static int fails;
#define REQUIRE(c, ...) do { if (!(c)) { fails++; fprintf(stderr, "FAIL %s:%d: ", __FILE__, __LINE__); \
    fprintf(stderr, __VA_ARGS__); fputc('\n', stderr); } } while (0)

/* ---- geometry ---- */
typedef struct {
    uint32_t ssz, n, page, unit;
} geo_t;

static const geo_t GEOS[] = { { 4096, 8, 256, 4 }, { 4096, 16, 256, 1 }, { 4096, 5, 256, 16 }, { 1024, 12, 256, 8 },
                              { 4096, 32, 256, 4 } };

static void open_flash(const geo_t *g, uint64_t seed)
{
    m17s_sim_free(&F);
    if (m17s_sim_init(&F, g->ssz, g->n, g->page, g->unit, seed) != 0) {
        fprintf(stderr, "out of memory\n");
        exit(2);
    }
    m17s_sim_dev(&F, &D);
    memset(&C, 0, sizeof(C));
    C.work = work;
    C.work_size = sizeof(work);
}

/* ---- reference model ---- */
#define NT 4
#define NID 40
#define MAXV 700
#define NB 8
#define BTYPE 0x50
static const uint8_t TYPES[NT] = { 0x10, 0x11, 0x20, 0x30 };

typedef struct {
    bool present;
    uint16_t len;
    uint8_t ver;
    uint32_t seed;
} mval_t;

typedef struct {
    bool present;
    uint32_t len, seed;
} bval_t;

static mval_t MV[NT][NID];
static bval_t BV[NB];

static uint8_t gen(uint32_t seed, uint32_t i)
{
    uint32_t x = seed * 2654435761u + i * 40503u;
    x ^= x >> 13;
    return (uint8_t)(x * 0x9E3779B1u >> 24);
}

typedef struct {
    int kind;       /* 0 none, 1 key, 2 blob */
    int t, id;
    mval_t oldv, newv;
    bval_t oldb, newb;
} flight_t;

typedef struct {
    uint64_t cuts, ok_old, ok_new, lost, dup, phantom, mount_cuts, verifies, check_fail;
} pcstats_t;

static uint8_t vbuf[4096];
static uint8_t bbuf[4 * 4096];

typedef struct {
    bool seen[NT][NID];
    mval_t act[NT][NID];
    bool actbad[NT][NID];
    bool bseen[NB];
    bval_t bact[NB];
    int phantom;
} actual_t;

static actual_t A;

static int tindex(uint8_t t)
{
    for (int i = 0; i < NT; i++) {
        if (TYPES[i] == t) {
            return i;
        }
    }
    return -1;
}

static int act_cb(void *ctx, const m17s_info_t *in)
{
    (void)ctx;
    if (in->type == BTYPE) {
        if (in->id == 0 || in->id > NB) {
            A.phantom++;
            return 0;
        }
        uint8_t mb[32];
        int r = m17s_read(&S, in, mb, sizeof(mb));
        bval_t *b = &A.bact[in->id - 1];
        A.bseen[in->id - 1] = true;
        if (r < 14) {
            b->present = false;
            return 0;
        }
        b->present = true;
        b->len = (uint32_t)mb[2] | (uint32_t)mb[3] << 8 | (uint32_t)mb[4] << 16 | (uint32_t)mb[5] << 24;
        b->seed = (uint32_t)mb[10] | (uint32_t)mb[11] << 8 | (uint32_t)mb[12] << 16 | (uint32_t)mb[13] << 24;
        return 0;
    }
    int t = tindex(in->type);
    if (t < 0 || in->id >= NID) {
        A.phantom++;
        return 0;
    }
    if (A.seen[t][in->id]) {
        A.phantom++;   /* two live records for one key */
    }
    A.seen[t][in->id] = true;
    mval_t *v = &A.act[t][in->id];
    v->present = true;
    v->len = in->len;
    v->ver = in->ver;
    int r = m17s_read(&S, in, vbuf, sizeof(vbuf));
    if (r < 0 || in->len < 4) {
        A.actbad[t][in->id] = true;
        return 0;
    }
    v->seed = (uint32_t)vbuf[0] | (uint32_t)vbuf[1] << 8 | (uint32_t)vbuf[2] << 16 | (uint32_t)vbuf[3] << 24;
    for (uint32_t i = 4; i < in->len; i++) {
        if (vbuf[i] != gen(v->seed, i)) {
            A.actbad[t][in->id] = true;
            break;
        }
    }
    return 0;
}

static bool blob_matches(int k, const bval_t *b)
{
    for (uint32_t o = 0; o < b->len; o += sizeof(bbuf)) {
        uint32_t n = b->len - o < sizeof(bbuf) ? b->len - o : (uint32_t)sizeof(bbuf);
        if (m17s_blob_read(&S, BTYPE, (uint32_t)k + 1u, o, bbuf, n) != M17S_OK) {
            return false;
        }
        for (uint32_t i = 0; i < n; i++) {
            if (bbuf[i] != gen(b->seed, o + i)) {
                return false;
            }
        }
    }
    return true;
}

static bool same(const mval_t *a, const mval_t *b)
{
    return a->present == b->present && (!a->present || (a->len == b->len && a->ver == b->ver && a->seed == b->seed));
}

static bool sameb(const bval_t *a, const bval_t *b)
{
    return a->present == b->present && (!a->present || (a->len == b->len && a->seed == b->seed));
}

/* Compare the store with the model. The in-flight key may hold its old or its new value; the model takes what the
 * store holds. Returns the number of discrepancies outside the in-flight key. */
static int verify(const flight_t *fl, pcstats_t *ps)
{
    memset(&A, 0, sizeof(A));
    int r = m17s_iter(&S, M17S_T_ANY, act_cb, NULL);
    REQUIRE(r >= 0, "iter %d", r);
    int bad = 0;
    for (int t = 0; t < NT; t++) {
        for (int id = 0; id < NID; id++) {
            mval_t *a = &A.act[t][id];
            bool inflight = fl && fl->kind == 1 && fl->t == t && fl->id == id;
            if (A.actbad[t][id]) {
                bad++;
                continue;
            }
            if (inflight) {
                if (same(a, &fl->newv)) {
                    ps->ok_new++;
                    MV[t][id] = fl->newv;
                } else if (same(a, &fl->oldv)) {
                    ps->ok_old++;
                    MV[t][id] = fl->oldv;
                } else {
                    bad++;
                    MV[t][id] = *a;
                }
                continue;
            }
            if (!same(a, &MV[t][id])) {
                if (a->present && !MV[t][id].present) {
                    ps->phantom++;
                }
                bad++;
                MV[t][id] = *a;
            }
        }
    }
    for (int k = 0; k < NB; k++) {
        bval_t *a = &A.bact[k];
        bool inflight = fl && fl->kind == 2 && fl->id == k;
        if (a->present && !blob_matches(k, a)) {
            bad++;
            continue;
        }
        if (inflight) {
            if (sameb(a, &fl->newb)) {
                ps->ok_new++;
                BV[k] = fl->newb;
            } else if (sameb(a, &fl->oldb)) {
                ps->ok_old++;
                BV[k] = fl->oldb;
            } else {
                bad++;
                BV[k] = *a;
            }
            continue;
        }
        if (!sameb(a, &BV[k])) {
            bad++;
            BV[k] = *a;
        }
    }
    if (A.phantom) {
        ps->dup += (uint64_t)A.phantom;
        bad += A.phantom;
    }
    ps->verifies++;
    return bad;
}

static uint16_t pick_len(void)
{
    uint32_t p = rn(100), mx = m17s_max_payload(&S);
    uint32_t len = p < 70 ? 20 + rn(100) : p < 90 ? 120 + rn(180) : 300 + rn(400);
    len = len > mx ? mx : len;
    len = len > MAXV ? MAXV : len;
    return (uint16_t)(len < 4 ? 4 : len);
}

static uint32_t seedctr = 1;

/* One random operation. Fills fl with what the store may hold afterwards if it is cut short. Returns the store's
 * result. */
static int do_op(flight_t *fl)
{
    uint32_t p = rn(100);
    memset(fl, 0, sizeof(*fl));
    if (p < 65) {
        int t = (int)rn(NT), id = (int)rn(NID);
        mval_t nv = { true, pick_len(), (uint8_t)rn(3), seedctr++ };
        fl->kind = 1;
        fl->t = t;
        fl->id = id;
        fl->oldv = MV[t][id];
        fl->newv = nv;
        vbuf[0] = (uint8_t)nv.seed;
        vbuf[1] = (uint8_t)(nv.seed >> 8);
        vbuf[2] = (uint8_t)(nv.seed >> 16);
        vbuf[3] = (uint8_t)(nv.seed >> 24);
        for (uint32_t i = 4; i < nv.len; i++) {
            vbuf[i] = gen(nv.seed, i);
        }
        int r = m17s_put(&S, TYPES[t], (uint32_t)id, nv.ver, vbuf, nv.len);
        if (r == M17S_OK) {
            MV[t][id] = nv;
        }
        return r;
    }
    if (p < 82) {
        int t = (int)rn(NT), id = (int)rn(NID);
        fl->kind = 1;
        fl->t = t;
        fl->id = id;
        fl->oldv = MV[t][id];
        memset(&fl->newv, 0, sizeof(fl->newv));
        int r = m17s_del(&S, TYPES[t], (uint32_t)id);
        if (r == M17S_OK || r == M17S_ERR_NOENT) {
            memset(&MV[t][id], 0, sizeof(mval_t));
        }
        return r;
    }
    if (p < 92) {
        int k = (int)rn(NB);
        fl->kind = 2;
        fl->id = k;
        fl->oldb = BV[k];
        if (BV[k].present) {
            memset(&fl->newb, 0, sizeof(fl->newb));
            int r = m17s_blob_del(&S, BTYPE, (uint32_t)k + 1u);
            if (r == M17S_OK) {
                memset(&BV[k], 0, sizeof(bval_t));
            }
            return r;
        }
        uint32_t chunk = m17s_max_payload(&S) < 1500 ? m17s_max_payload(&S) : 1500;
        uint32_t nch = 1 + rn(3), len = 0, seed = seedctr++;
        bval_t nb = { true, 0, seed };
        int r = m17s_blob_begin(&S, BTYPE, (uint32_t)k + 1u);
        for (uint32_t c = 0; r == M17S_OK && c < nch; c++) {
            uint32_t n = 50 + rn(chunk - 50);
            for (uint32_t i = 0; i < n; i++) {
                bbuf[i] = gen(seed, len + i);
            }
            r = m17s_blob_append(&S, bbuf, (uint16_t)n);
            len += n;
        }
        nb.len = len;
        fl->newb = nb;
        if (r == M17S_OK) {
            uint8_t meta[4] = { (uint8_t)seed, (uint8_t)(seed >> 8), (uint8_t)(seed >> 16), (uint8_t)(seed >> 24) };
            r = m17s_blob_commit(&S, 1, meta, 4);
        }
        if (r == M17S_OK) {
            BV[k] = nb;
        } else if (S.blob_id && F.powered) {
            m17s_blob_abort(&S);
        }
        if (!F.powered) {
            S.blob_id = 0;
        }
        return r;
    }
    if (p < 96) {
        return m17s_gc_step(&S) == M17S_ERR_IO ? M17S_ERR_IO : M17S_OK;
    }
    return M17S_OK;
}

static void reset_model(void)
{
    memset(MV, 0, sizeof(MV));
    memset(BV, 0, sizeof(BV));
}

/* Mount after a cut; maybe cut the mount itself (its recovery writes) */
static int remount(pcstats_t *ps, bool may_cut)
{
    for (int tries = 0; tries < 8; tries++) {
        m17s_sim_power_on(&F);
        if (may_cut && tries == 0 && rn(100) < 30) {
            m17s_sim_cut_after(&F, rn(12), rn(2) ? M17S_CUT_SCATTER : M17S_CUT_PREFIX);
        }
        int r = m17s_mount(&S, &D, &C);
        if (!F.powered) {
            ps->mount_cuts++;
            continue;
        }
        m17s_sim_power_on(&F);
        return r;
    }
    return M17S_ERR_IO;
}

static void json_open(const char *path)
{
    J = path ? fopen(path, "w") : NULL;
}

static void pc_json(const char *mode, uint64_t seed, const pcstats_t *ps, double secs, const char *extra)
{
    printf("%s: cuts %llu (in mount %llu), old kept %llu, new kept %llu, lost %llu, duplicate %llu, phantom %llu, "
           "verifications %llu, check failures %llu, %.1f s\n",
           mode, (unsigned long long)ps->cuts, (unsigned long long)ps->mount_cuts, (unsigned long long)ps->ok_old,
           (unsigned long long)ps->ok_new, (unsigned long long)ps->lost, (unsigned long long)ps->dup,
           (unsigned long long)ps->phantom, (unsigned long long)ps->verifies, (unsigned long long)ps->check_fail,
           secs);
    if (J) {
        fprintf(J,
                "{\"schema\":\"m17s-campaign/1\",\"label\":\"SIMULATION\",\"mode\":\"%s\",\"seed\":%llu,"
                "\"cuts\":%llu,\"mount_cuts\":%llu,\"ok_old\":%llu,\"ok_new\":%llu,\"lost\":%llu,\"duplicate\":%llu,"
                "\"phantom\":%llu,\"verifications\":%llu,\"check_failures\":%llu,\"seconds\":%.2f,"
                "\"sim_violations\":%llu%s}\n",
                mode, (unsigned long long)seed, (unsigned long long)ps->cuts, (unsigned long long)ps->mount_cuts,
                (unsigned long long)ps->ok_old, (unsigned long long)ps->ok_new, (unsigned long long)ps->lost,
                (unsigned long long)ps->dup, (unsigned long long)ps->phantom, (unsigned long long)ps->verifies,
                (unsigned long long)ps->check_fail, secs,
                (unsigned long long)(F.violations_page + F.violations_align + F.violations_01), extra ? extra : "");
    }
}

/* ---- power-cut campaign ---- */
static void run_powercut(uint64_t seed, uint64_t count)
{
    pcstats_t ps;
    memset(&ps, 0, sizeof(ps));
    double t0 = now_us();
    uint64_t viol = 0, cutmode[2] = { 0, 0 }, gc_cuts = 0;
    size_t ngeo = sizeof(GEOS) / sizeof(GEOS[0]);
    uint64_t per_geo = count / ngeo + 1;
    for (size_t g = 0; g < ngeo; g++) {
        rngs = seed * 7919u + g + 1u;
        open_flash(&GEOS[g], seed + g);
        reset_model();
        REQUIRE(m17s_mount(&S, &D, &C) == M17S_OK, "first mount");
        uint64_t cuts_here = 0;
        for (uint64_t it = 0; cuts_here < per_geo && it < per_geo * 400; it++) {
            flight_t fl;
            bool arm = rn(100) < 70;
            m17s_cut_mode_t mode = rn(2) ? M17S_CUT_SCATTER : M17S_CUT_PREFIX;
            if (arm) {
                /* mostly early in the operation; sometimes deep enough to land in a garbage collection, and
                 * sometimes on the next erase whenever it comes */
                uint32_t w = rn(100);
                if (w < 10) {
                    m17s_sim_cut_erase(&F, mode);
                } else {
                    m17s_sim_cut_after(&F, w < 80 ? rn(8) : rn(300), mode);
                }
            }
            uint32_t gc_before = S.st.gc_runs;
            int r = do_op(&fl);
            bool cut = !F.powered;
            m17s_sim_cut_after(&F, -1, mode);
            F.cut_next_erase = false;
            if (!cut) {
                REQUIRE(r == M17S_OK || r == M17S_ERR_FULL || r == M17S_ERR_NOENT || r == M17S_ERR_QUOTA ||
                            r == M17S_ERR_EXIST, "op result %d (%s) without a cut", r, m17s_strerror(r));
                if (it % 97 == 0) {
                    int bad = verify(NULL, &ps);
                    REQUIRE(bad == 0, "verify without cut: %d", bad);
                    ps.lost += (uint64_t)bad;
                    int ck = m17s_check(&S);
                    REQUIRE(ck == 0, "check %d", ck);
                    ps.check_fail += ck != 0;
                }
                continue;
            }
            ps.cuts++;
            cuts_here++;
            cutmode[mode]++;
            gc_cuts += S.st.gc_runs != gc_before;
            r = remount(&ps, true);
            REQUIRE(r == M17S_OK, "remount after cut: %d", r);
            int bad = verify(&fl, &ps);
            REQUIRE(bad == 0, "after cut %llu (geometry %zu, op kind %d): %d discrepancies", (unsigned long long)ps.cuts,
                    g, fl.kind, bad);
            ps.lost += (uint64_t)bad;
            int ck = m17s_check(&S);
            REQUIRE(ck == 0, "check after cut: %d", ck);
            ps.check_fail += ck != 0;
        }
        viol += F.violations_page + F.violations_align + F.violations_01;
        if (F.violations_page + F.violations_align + F.violations_01) {
            fprintf(stderr, "geometry %zu: page %llu align %llu 01 %llu\n", g, (unsigned long long)F.violations_page,
                    (unsigned long long)F.violations_align, (unsigned long long)F.violations_01);
        }
    }
    char extra[256];
    snprintf(extra, sizeof(extra), ",\"cuts_prefix\":%llu,\"cuts_scatter\":%llu,\"cuts_during_gc\":%llu,"
             "\"geometries\":%zu",
             (unsigned long long)cutmode[0], (unsigned long long)cutmode[1], (unsigned long long)gc_cuts, ngeo);
    REQUIRE(viol == 0, "simulator violations %llu", (unsigned long long)viol);
    pc_json("powercut", seed, &ps, (now_us() - t0) / 1e6, extra);
}

/* ---- restarts ---- */
static void run_restarts(uint64_t seed, uint64_t count)
{
    pcstats_t ps;
    memset(&ps, 0, sizeof(ps));
    rngs = seed;
    open_flash(&GEOS[0], seed);
    reset_model();
    REQUIRE(m17s_mount(&S, &D, &C) == M17S_OK, "mount");
    double t0 = now_us(), mount_max = 0, mount_sum = 0, mount_dev_max = 0;
    for (uint64_t i = 0; i < count; i++) {
        uint32_t n = 1 + rn(10);
        for (uint32_t k = 0; k < n; k++) {
            flight_t fl;
            do_op(&fl);
        }
        double a = now_us(), td = F.t_us;
        int r = m17s_mount(&S, &D, &C);
        double dt = now_us() - a, dd = F.t_us - td;
        mount_sum += dt;
        mount_max = dt > mount_max ? dt : mount_max;
        mount_dev_max = dd > mount_dev_max ? dd : mount_dev_max;
        REQUIRE(r == M17S_OK, "mount %d", r);
        int bad = verify(NULL, &ps);
        REQUIRE(bad == 0, "restart %llu: %d", (unsigned long long)i, bad);
        ps.lost += (uint64_t)bad;
        REQUIRE(S.st.dup_resolved == 0 && S.st.torn_records == 0, "clean restart left work");
    }
    ps.cuts = 0;
    char extra[256];
    snprintf(extra, sizeof(extra), ",\"restarts\":%llu,\"mount_host_us_mean\":%.1f,\"mount_host_us_max\":%.1f,"
             "\"mount_device_ms_max_est\":%.2f",
             (unsigned long long)count, mount_sum / (double)count, mount_max, mount_dev_max / 1000.0);
    pc_json("restarts", seed, &ps, (now_us() - t0) / 1e6, extra);
    printf("restarts: %llu, mount host mean %.1f us max %.1f us, estimated device mount max %.2f ms\n",
           (unsigned long long)count, mount_sum / (double)count, mount_max, mount_dev_max / 1000.0);
}

/* ---- corruption isolation ---- */
static void run_corrupt(uint64_t seed, uint64_t count)
{
    uint64_t trials = 0, isolated = 0, other_damage = 0, wrong_data = 0, affected_lost = 0, affected_kept = 0;
    double t0 = now_us();
    rngs = seed;
    for (uint64_t i = 0; i < count; i++) {
        open_flash(&GEOS[i % 2], seed + i);
        reset_model();
        m17s_mount(&S, &D, &C);
        for (int k = 0; k < 60; k++) {
            flight_t fl;
            do_op(&fl);
        }
        /* pick a live record and flip one bit anywhere in it */
        memset(&A, 0, sizeof(A));
        m17s_iter(&S, M17S_T_ANY, act_cb, NULL);
        int t, id, tries = 0;
        do {
            t = (int)rn(NT);
            id = (int)rn(NID);
        } while (!MV[t][id].present && ++tries < 500);
        if (!MV[t][id].present) {
            continue;
        }
        m17s_info_t in;
        if (m17s_find(&S, TYPES[t], (uint32_t)id, &in) != M17S_OK) {
            continue;
        }
        uint32_t span = m17s_rec_size(&S, in.len);
        uint32_t at = in.addr + rn(span);
        m17s_sim_flip(&F, at, (unsigned)rn(8));
        trials++;
        pcstats_t ps;
        memset(&ps, 0, sizeof(ps));
        m17s_mount(&S, &D, &C);
        /* every other key must be exactly as before; the damaged one may be intact or gone, never wrong */
        memset(&A, 0, sizeof(A));
        m17s_iter(&S, M17S_T_ANY, act_cb, NULL);
        bool others_ok = true;
        for (int tt = 0; tt < NT; tt++) {
            for (int ii = 0; ii < NID; ii++) {
                if (tt == t && ii == id) {
                    continue;
                }
                if (A.actbad[tt][ii] || !same(&A.act[tt][ii], &MV[tt][ii])) {
                    others_ok = false;
                }
            }
        }
        for (int k = 0; k < NB; k++) {
            if (A.bact[k].present != BV[k].present || (BV[k].present && !blob_matches(k, &BV[k]))) {
                others_ok = false;
            }
        }
        uint16_t len;
        int r = m17s_get(&S, TYPES[t], (uint32_t)id, vbuf, sizeof(vbuf), &len, NULL);
        if (r == M17S_OK) {
            uint32_t sd = (uint32_t)vbuf[0] | (uint32_t)vbuf[1] << 8 | (uint32_t)vbuf[2] << 16 |
                          (uint32_t)vbuf[3] << 24;
            bool ok = len == MV[t][id].len && sd == MV[t][id].seed;
            for (uint32_t b = 4; ok && b < len; b++) {
                ok = vbuf[b] == gen(sd, b);
            }
            if (ok) {
                affected_kept++;
            } else {
                wrong_data++;
            }
        } else {
            affected_lost++;
        }
        if (others_ok) {
            isolated++;
        } else {
            other_damage++;
        }
        REQUIRE(others_ok, "corruption of one record changed another (trial %llu)", (unsigned long long)trials);
        REQUIRE(m17s_check(&S) == 0, "check after corruption");
    }
    REQUIRE(wrong_data == 0, "wrong data returned %llu times", (unsigned long long)wrong_data);
    printf("corrupt: %llu single-bit flips; others intact in %llu, others damaged %llu; the hit record kept %llu, "
           "dropped %llu, wrong data %llu, %.1f s\n",
           (unsigned long long)trials, (unsigned long long)isolated, (unsigned long long)other_damage,
           (unsigned long long)affected_kept, (unsigned long long)affected_lost, (unsigned long long)wrong_data,
           (now_us() - t0) / 1e6);
    if (J) {
        fprintf(J, "{\"schema\":\"m17s-campaign/1\",\"label\":\"SIMULATION\",\"mode\":\"corrupt\",\"seed\":%llu,"
                   "\"trials\":%llu,\"isolated\":%llu,\"other_damage\":%llu,\"hit_kept\":%llu,\"hit_dropped\":%llu,"
                   "\"wrong_data\":%llu}\n",
                (unsigned long long)seed, (unsigned long long)trials, (unsigned long long)isolated,
                (unsigned long long)other_damage, (unsigned long long)affected_kept,
                (unsigned long long)affected_lost, (unsigned long long)wrong_data);
    }
}

/* ---- message workload ---- */
static const char *HE_WORDS[] = { "שלום", "מה", "שלומך", "אני", "בדרך", "הביתה", "נפגש", "מחר", "בבוקר", "תודה",
                                  "רבה", "קיבלתי", "את", "ההודעה", "בסדר", "גמור", "ממסר", "תדר", "סוללה", "טעינה" };
static const char *EN_WORDS[] = { "QSL", "73", "on", "my", "way", "home", "see", "you", "at", "the", "repeater",
                                  "battery", "low", "copy", "thanks", "meet", "tomorrow", "morning", "test", "M17" };

static uint16_t make_text(char *out, uint32_t maxb, int style)
{
    uint32_t want = style == 2 ? maxb : 10 + rn(style ? 150 : 70);
    want = want > maxb ? maxb : want;
    uint32_t o = 0;
    while (o < want) {
        const char *w = rn(100) < 60 ? HE_WORDS[rn(20)] : EN_WORDS[rn(20)];
        size_t l = strlen(w);
        if (o + l + 1 > want) {
            break;
        }
        if (o) {
            out[o++] = ' ';
        }
        memcpy(out + o, w, l);
        o += (uint32_t)l;
    }
    out[o] = 0;
    return (uint16_t)o;
}

typedef struct {
    double sum, max, dev_sum, dev_max;
    uint64_t n;
} lat_t;

static void lat_add(lat_t *l, double us, double dev)
{
    l->sum += us;
    l->max = us > l->max ? us : l->max;
    l->dev_sum += dev;
    l->dev_max = dev > l->dev_max ? dev : l->dev_max;
    l->n++;
}

static void lat_json(FILE *j, const char *name, const lat_t *l, bool last)
{
    fprintf(j, "\"%s\":{\"n\":%llu,\"host_us_mean\":%.2f,\"host_us_max\":%.1f,\"device_ms_mean_est\":%.3f,"
               "\"device_ms_max_est\":%.2f}%s",
            name, (unsigned long long)l->n, l->n ? l->sum / (double)l->n : 0, l->max,
            l->n ? l->dev_sum / (double)l->n / 1000.0 : 0, l->dev_max / 1000.0, last ? "" : ",");
}

static void run_ops(uint64_t seed, uint64_t count, uint32_t kib)
{
    m17m_t m;
    geo_t g = { 4096, kib / 4u, 256, 4 };
    if (g.n > M17S_MAX_SECTORS) {
        g.n = M17S_MAX_SECTORS;
    }
    rngs = seed;
    open_flash(&g, seed);
    static m17s_cat_t cats[] = { { M17M_T_MSG, 0 }, { M17M_T_DLV, 0 }, { M17M_T_SET, 0 }, { 0, 0 } };
    uint32_t usable = (g.n - 2u) * (g.ssz - 24u);
    cats[0].quota = usable * 70u / 100u;
    cats[1].quota = usable * 10u / 100u;
    C.cats = cats;
    REQUIRE(m17s_mount(&S, &D, &C) == M17S_OK, "mount");
    m17m_open(&m, &S);
    lat_t l_add = { 0 }, l_state = { 0 }, l_get = { 0 }, l_del = { 0 }, l_set = { 0 }, l_list = { 0 }, l_mount = { 0 };
    uint64_t mismatches = 0, he_msgs = 0, errors = 0, user_bytes = 0;
    double t0 = now_us();
    uint32_t sample_id = 0;
    for (uint64_t i = 0; i < count; i++) {
        uint32_t p = rn(1000);
        double a = now_us(), td = F.t_us;
        if (p < 450) {
            m17m_msg_t x;
            memset(&x, 0, sizeof(x));
            strcpy(x.peer, rn(2) ? "4X1ABC" : "4Z5XYZ");
            x.text_len = make_text(x.text, M17M_TEXT_MAX, (int)rn(3));
            x.flags = rn(2) ? M17M_F_OUT : M17M_F_UNREAD;
            x.state = (x.flags & M17M_F_OUT) ? M17M_ST_PENDING : M17M_ST_NONE;
            x.time = rn(10) ? (uint32_t)(8e8 + i) : M17M_TIME_UNKNOWN;
            x.time_q = x.time == M17M_TIME_UNKNOWN ? M17M_TQ_UNKNOWN : M17M_TQ_GPS;
            x.conv = 1 + rn(8);
            he_msgs += (unsigned char)x.text[0] >= 0xD7 || (unsigned char)x.text[0] == 0xD6;
            int r = m17m_msg_add(&m, &x);
            if (r == M17S_OK) {
                user_bytes += x.text_len;
                if (rn(10) == 0) {
                    sample_id = x.id;
                }
            } else {
                errors++;
            }
            lat_add(&l_add, now_us() - a, F.t_us - td);
        } else if (p < 650) {
            uint32_t id = m.next_id > 1 ? m.next_id - 1 - rn(20) : 1;
            m17m_msg_set_state(&m, id, (uint8_t)(2 + rn(3)));
            lat_add(&l_state, now_us() - a, F.t_us - td);
        } else if (p < 850) {
            m17m_msg_t x;
            uint32_t id = sample_id ? sample_id : 1;
            int r = m17m_msg_get(&m, id, &x);
            if (r == M17S_OK && !m17m_utf8_valid(x.text, x.text_len)) {
                mismatches++;
            }
            lat_add(&l_get, now_us() - a, F.t_us - td);
        } else if (p < 930) {
            uint32_t id = m.next_id > 50 ? m.next_id - 50 + rn(50) : 1;
            m17m_msg_del(&m, id);
            lat_add(&l_del, now_us() - a, F.t_us - td);
        } else if (p < 960) {
            m17m_set_u8(&m, (uint8_t)(1 + rn(5)), (uint8_t)(1 + rn(10)), (uint8_t)rn(4));
            lat_add(&l_set, now_us() - a, F.t_us - td);
        } else if (p < 990) {
            uint32_t ids[10];
            m17m_msg_list(&m, 0, ids, 10);
            lat_add(&l_list, now_us() - a, F.t_us - td);
        } else {
            REQUIRE(m17s_mount(&S, &D, &C) == M17S_OK, "remount");
            m17m_open(&m, &S);
            lat_add(&l_mount, now_us() - a, F.t_us - td);
        }
    }
    double secs = (now_us() - t0) / 1e6;
    REQUIRE(m17s_check(&S) == 0, "check after ops");
    REQUIRE(mismatches == 0, "bad text read back %llu", (unsigned long long)mismatches);
    uint32_t emin = UINT32_MAX, emax = 0;
    double esum = 0, esq = 0;
    for (uint32_t i = 0; i < g.n; i++) {
        emin = F.erase_count[i] < emin ? F.erase_count[i] : emin;
        emax = F.erase_count[i] > emax ? F.erase_count[i] : emax;
        esum += F.erase_count[i];
        esq += (double)F.erase_count[i] * F.erase_count[i];
    }
    double emean = esum / g.n, esd = sqrt(esq / g.n - emean * emean);
    double wa = user_bytes ? (double)F.prog_bytes / (double)user_bytes : 0;
    printf("ops %u KiB: %llu ops in %.1f s; messages now %d; retention deleted %u; WA %.2f (flash bytes programmed per "
           "text byte); erases min %u max %u mean %.1f sd %.2f; max programs per page %u; errors %llu\n",
           kib, (unsigned long long)count, secs, m17m_msg_count(&m), m.retention_deleted, wa, emin, emax, emean, esd,
           F.max_page_progs, (unsigned long long)errors);
    if (J) {
        fprintf(J, "{\"schema\":\"m17s-campaign/1\",\"label\":\"SIMULATION\",\"mode\":\"ops\",\"seed\":%llu,"
                   "\"kib\":%u,\"ops\":%llu,\"seconds\":%.2f,\"messages_end\":%d,\"retention_deleted\":%u,"
                   "\"hebrew_first_word_msgs\":%llu,\"write_amplification\":%.3f,\"user_text_bytes\":%llu,"
                   "\"flash_bytes_programmed\":%llu,\"erase_min\":%u,\"erase_max\":%u,\"erase_mean\":%.2f,"
                   "\"erase_sd\":%.3f,\"erase_counts\":[",
                (unsigned long long)seed, kib, (unsigned long long)count, secs, m17m_msg_count(&m),
                m.retention_deleted, (unsigned long long)he_msgs, wa, (unsigned long long)user_bytes,
                (unsigned long long)F.prog_bytes, emin, emax, emean, esd);
        for (uint32_t i = 0; i < g.n; i++) {
            fprintf(J, "%s%u", i ? "," : "", F.erase_count[i]);
        }
        fprintf(J, "],\"max_page_programs\":%u,\"errors\":%llu,\"gc_runs\":%u,\"latency\":{", F.max_page_progs,
                (unsigned long long)errors, S.st.gc_runs);
        lat_json(J, "msg_add", &l_add, false);
        lat_json(J, "msg_set_state", &l_state, false);
        lat_json(J, "msg_get", &l_get, false);
        lat_json(J, "msg_del", &l_del, false);
        lat_json(J, "setting_put", &l_set, false);
        lat_json(J, "msg_list10", &l_list, false);
        lat_json(J, "mount_open", &l_mount, true);
        fprintf(J, "},\"static_ram_m17s_t\":%zu,\"heap_bytes\":0}\n", sizeof(m17s_t));
    }
}

/* ---- capacity: fill each hypothetical allocation ---- */
static int fill_count(uint32_t kib, uint16_t text_bytes, int hebrew)
{
    geo_t g = { 4096, kib / 4u, 256, 4 };
    open_flash(&g, kib);
    REQUIRE(m17s_mount(&S, &D, &C) == M17S_OK, "mount");
    m17m_t m;
    m17m_open(&m, &S);
    m17m_msg_t x;
    memset(&x, 0, sizeof(x));
    strcpy(x.peer, "4X1ABC");
    x.flags = M17M_F_UNREAD;
    x.time = 800000000u;
    x.time_q = M17M_TQ_GPS;
    x.conv = 1;
    uint32_t o = 0;
    while (o + (hebrew ? 2u : 1u) <= text_bytes) {
        if (hebrew) {
            memcpy(x.text + o, "ש", 2);
            o += 2;
        } else {
            x.text[o++] = 'a';
        }
    }
    x.text_len = (uint16_t)o;
    int n = 0;
    while (m17m_msg_add(&m, &x) == M17S_OK) {
        n++;
    }
    return n;
}

static int fill_voice(uint32_t kib, uint32_t bytes)
{
    geo_t g = { 4096, kib / 4u, 256, 4 };
    open_flash(&g, kib + 7u);
    REQUIRE(m17s_mount(&S, &D, &C) == M17S_OK, "mount");
    m17m_t m;
    m17m_open(&m, &S);
    static uint8_t fr[4096];
    memset(fr, 0x5A, sizeof(fr));
    int n = 0;
    uint16_t chunk = m17s_max_payload(&S);
    for (;;) {
        uint32_t id;
        if (m17m_voice_begin(&m, &id) != M17S_OK) {
            break;
        }
        int r = M17S_OK;
        for (uint32_t o = 0; r == M17S_OK && o < bytes; o += chunk) {
            uint32_t k = bytes - o < chunk ? bytes - o : chunk;
            r = m17m_voice_append(&m, fr, (uint16_t)k);
        }
        m17m_voice_t vm = { 1, bytes / 8u * 40u, M17M_TIME_UNKNOWN, 0, 0, "4X1ABC", 0 };
        if (r == M17S_OK) {
            r = m17m_voice_commit(&m, &vm);
        }
        if (r != M17S_OK) {
            m17s_blob_abort(&S);
            break;
        }
        n++;
    }
    return n;
}

static void run_capacity(void)
{
    static const uint32_t KIB[] = { 16, 32, 64, 128, 256, 512, 1024, 2048, 4096 };
    static const uint32_t VSEC[] = { 5, 10, 15, 30, 60 };
    if (J) {
        fprintf(J, "{\"schema\":\"m17s-capacity-measured/1\",\"label\":\"SIMULATION\",\"note\":\"filled on synthetic "
                   "flash through the m17m model with no quotas; 4 KiB sectors, 4-byte program unit\",\"rows\":[");
    }
    for (size_t k = 0; k < sizeof(KIB) / sizeof(KIB[0]); k++) {
        uint32_t kib = KIB[k];
        int typ = fill_count(kib, 48, 0), typ_he = fill_count(kib, 96, 1), max80 = fill_count(kib, 80, 0),
            max160 = fill_count(kib, 160, 0), max255 = fill_count(kib, 255, 0);
        printf("%5u KiB: messages typical 48 B %d, Hebrew 48 letters %d, 80 B %d, 160 B %d, 255 B %d; voice 1600:",
               kib, typ, typ_he, max80, max160, max255);
        if (J) {
            fprintf(J, "%s{\"kib\":%u,\"msg_typical_48B\":%d,\"msg_hebrew_48ch\":%d,\"msg_80B\":%d,\"msg_160B\":%d,"
                       "\"msg_255B\":%d,\"voice_1600\":{",
                    k ? "," : "", kib, typ, typ_he, max80, max160, max255);
        }
        for (size_t v = 0; v < sizeof(VSEC) / sizeof(VSEC[0]); v++) {
            int nv = fill_voice(kib, VSEC[v] * 200u);   /* Codec 2 1600: 200 bytes per second */
            printf(" %us=%d", VSEC[v], nv);
            if (J) {
                fprintf(J, "%s\"%u\":%d", v ? "," : "", VSEC[v], nv);
            }
        }
        printf("\n");
        if (J) {
            fprintf(J, "}}");
        }
    }
    if (J) {
        fprintf(J, "]}\n");
    }
}

/* ---- named scenarios ---- */
static void scenario(const char *name, bool ok, const char *detail)
{
    printf("  %-40s %s  %s\n", name, ok ? "PASS" : "FAIL", detail);
    REQUIRE(ok, "scenario %s", name);
    if (J) {
        fprintf(J, "{\"schema\":\"m17s-scenario/1\",\"label\":\"SIMULATION\",\"name\":\"%s\",\"pass\":%s,"
                   "\"detail\":\"%s\"}\n",
                name, ok ? "true" : "false", detail);
    }
}

static void put_key(uint8_t t, uint32_t id, uint32_t seed, uint16_t len)
{
    vbuf[0] = (uint8_t)seed;
    vbuf[1] = (uint8_t)(seed >> 8);
    vbuf[2] = (uint8_t)(seed >> 16);
    vbuf[3] = (uint8_t)(seed >> 24);
    for (uint32_t i = 4; i < len; i++) {
        vbuf[i] = gen(seed, i);
    }
    m17s_put(&S, t, id, 1, vbuf, len);
}

static bool key_is(uint8_t t, uint32_t id, uint32_t seed)
{
    uint16_t len;
    if (m17s_get(&S, t, id, vbuf, sizeof(vbuf), &len, NULL) != M17S_OK) {
        return false;
    }
    uint32_t sd = (uint32_t)vbuf[0] | (uint32_t)vbuf[1] << 8 | (uint32_t)vbuf[2] << 16 | (uint32_t)vbuf[3] << 24;
    return sd == seed;
}

static void run_scenarios(void)
{
    char d[200];
    geo_t g = { 4096, 8, 256, 4 };
    printf("scenarios:\n");
    /* erased memory */
    open_flash(&g, 1);
    int r = m17s_mount(&S, &D, &C);
    scenario("erased_memory_mounts_empty", r == M17S_OK && S.live_total == 0 && S.nfree == 8, "8 blank sectors");
    /* sector boundaries: records never cross a sector; fill exactly */
    for (uint32_t i = 0; i < 200; i++) {
        put_key(0x10, i % 10, i, (uint16_t)(1000 + (i % 7) * 100));
    }
    bool okb = m17s_check(&S) == 0;
    for (uint32_t i = 190; i < 200; i++) {
        okb = okb && key_is(0x10, i % 10, i);
    }
    scenario("sector_boundaries_large_records", okb && F.violations_page == 0, "1.0-1.6 KB records, 10 keys, 200 writes");
    /* program restrictions */
    snprintf(d, sizeof(d), "page %llu, alignment %llu, 0->1 %llu", (unsigned long long)F.violations_page,
             (unsigned long long)F.violations_align, (unsigned long long)F.violations_01);
    scenario("program_restrictions_respected", F.violations_page + F.violations_align + F.violations_01 == 0, d);
    /* invalid record length: a header with a good CRC whose length runs past the sector */
    open_flash(&g, 2);
    m17s_mount(&S, &D, &C);
    put_key(0x10, 1, 11, 100);
    put_key(0x10, 2, 22, 100);
    m17s_info_t in;
    m17s_find(&S, 0x10, 1, &in);
    {
        uint8_t h[24];
        memcpy(h, F.mem + in.addr, 24);
        h[12] = 0xF0;
        h[13] = 0x7F;   /* len 32752 */
        uint32_t crc = m17s_crc32(0, h, 20);
        memcpy(h + 20, &crc, 4);
        memcpy(F.mem + in.addr, h, 24);
    }
    m17s_mount(&S, &D, &C);
    scenario("invalid_record_length_isolated", !key_is(0x10, 1, 11) && key_is(0x10, 2, 22) && S.st.resyncs == 1,
             "the record after the bad header is found by resync");
    /* duplicate record id: a second live copy with a higher sequence, as a cut between commit and obsolete leaves */
    open_flash(&g, 3);
    m17s_mount(&S, &D, &C);
    put_key(0x10, 5, 55, 60);
    m17s_find(&S, 0x10, 5, &in);
    uint32_t sz = m17s_rec_size(&S, 60);
    uint32_t at = in.addr + sz;   /* append a copy with seq + 1 right after it */
    memcpy(F.mem + at, F.mem + in.addr, sz);
    {
        uint8_t *h = F.mem + at;
        uint32_t seq;
        memcpy(&seq, h + 8, 4);
        seq += 1;
        memcpy(h + 8, &seq, 4);
        uint32_t crc = m17s_crc32(0, h, 20);
        memcpy(h + 20, &crc, 4);
    }
    m17s_mount(&S, &D, &C);
    m17s_find(&S, 0x10, 5, &in);
    scenario("duplicate_record_ids_resolved", S.st.dup_resolved == 1 && in.addr == at && m17s_check(&S) == 0,
             "newest kept, older marked obsolete at mount");
    /* full storage and exhaustion */
    open_flash(&g, 4);
    m17s_mount(&S, &D, &C);
    uint32_t n = 0;
    while (1) {
        vbuf[0] = (uint8_t)n;
        if (m17s_put(&S, 0x10, n, 1, vbuf, 200) != M17S_OK) {
            break;
        }
        n++;
    }
    r = m17s_put(&S, 0x10, n, 1, vbuf, 200);
    bool exh = r == M17S_ERR_FULL && m17s_check(&S) == 0;
    m17s_mount(&S, &D, &C);
    uint16_t l2;
    for (uint32_t i = 0; i < n; i++) {
        exh = exh && m17s_get(&S, 0x10, i, vbuf, sizeof(vbuf), &l2, NULL) == M17S_OK && vbuf[0] == (uint8_t)i;
    }
    snprintf(d, sizeof(d), "%u records of 200 B fit; then FULL with nothing lost", n);
    scenario("full_storage_exhaustion", exh, d);
    /* storage exhaustion cycles: delete half, refill, repeat */
    bool cyc = true;
    for (int c = 0; c < 20 && cyc; c++) {
        for (uint32_t i = 0; i < n; i += 2) {
            m17s_del(&S, 0x10, i);
        }
        for (uint32_t i = 0; i < n; i += 2) {
            vbuf[0] = (uint8_t)(i + (uint32_t)c);
            cyc = cyc && m17s_put(&S, 0x10, i, 1, vbuf, 200) == M17S_OK;
        }
        cyc = cyc && m17s_check(&S) == 0;
    }
    scenario("repeated_full_storage_cycles", cyc, "20 delete-half/refill cycles at 100 % use");
    /* independent categories */
    open_flash(&g, 5);
    static const m17s_cat_t cats[] = { { 0x10, 8000 }, { 0x20, 3000 }, { 0, 0 } };
    C.cats = cats;
    m17s_mount(&S, &D, &C);
    put_key(0x20, 1, 777, 100);
    int q = 0;
    while (m17s_put(&S, 0x10, (uint32_t)q, 1, vbuf, 200) == M17S_OK) {
        q++;
    }
    r = m17s_put(&S, 0x10, 999, 1, vbuf, 200);
    bool ind = r == M17S_ERR_QUOTA && key_is(0x20, 1, 777);
    put_key(0x20, 2, 778, 100);
    ind = ind && key_is(0x20, 2, 778);
    scenario("independent_categories", ind, "a full message quota does not block or touch settings");
    C.cats = NULL;
    /* repeated boot without work */
    open_flash(&g, 6);
    m17s_mount(&S, &D, &C);
    put_key(0x10, 1, 1, 50);
    uint64_t pb = F.prog_bytes, eb = F.erases;
    for (int i = 0; i < 1000; i++) {
        m17s_mount(&S, &D, &C);
    }
    snprintf(d, sizeof(d), "1000 boots wrote %llu bytes and erased %llu sectors",
             (unsigned long long)(F.prog_bytes - pb), (unsigned long long)(F.erases - eb));
    scenario("repeated_boot_writes_nothing", F.prog_bytes == pb && F.erases == eb, d);
    bool rec = true;
    /* torn erases inside garbage collection: the next erase is cut, in both cut modes */
    open_flash(&g, 8);
    m17s_mount(&S, &D, &C);
    for (uint32_t i = 0; i < 60; i++) {
        put_key(0x10, i % 10, i, 300);
    }
    int torn = 0;
    uint32_t last[10];
    for (uint32_t i = 0; i < 10; i++) {
        last[i] = 50 + i;
    }
    for (int trial = 0; trial < 300; trial++) {
        m17s_sim_cut_erase(&F, trial & 1 ? M17S_CUT_SCATTER : M17S_CUT_PREFIX);
        /* up to 160 writes per trial (Phase 18A used 40): mount now frees all-dead sectors, so reaching the next
         * erase takes more writes; the requirement below (more than 250 torn erases) is unchanged */
        for (uint32_t i = 0; i < 160 && F.powered; i++) {
            uint32_t k = (uint32_t)(trial + (int)i) % 10u, sd = 100000u + (uint32_t)trial * 1000u + i;
            put_key(0x10, k, sd, 300);
            if (F.powered) {
                last[k] = sd;   /* completed before the cut */
            }
        }
        if (!F.powered) {
            torn++;
            m17s_sim_power_on(&F);
            rec = rec && m17s_mount(&S, &D, &C) == M17S_OK;
        }
        m17s_sim_power_on(&F);
        rec = rec && m17s_check(&S) == 0;
        for (uint32_t i = 0; i < 10; i++) {
            rec = rec && key_is(0x10, i, last[i]);
        }
    }
    snprintf(d, sizeof(d), "%d erases torn inside garbage collection; every completed write survived", torn);
    scenario("interrupted_gc_and_erase", rec && torn > 250, d);
    /* configuration migration through the model: v0 -> v1, repeated */
    open_flash(&g, 9);
    m17s_mount(&S, &D, &C);
    m17m_t m;
    m17m_open(&m, &S);
    bool mig = true;
    for (int round = 0; round < 50 && mig; round++) {
        for (uint32_t id = 1; id <= 5; id++) {
            uint8_t v0[30];
            memset(v0, 0, sizeof(v0));
            memset(v0 + 2, 0xFF, 4);
            memcpy(v0 + 6, "4X1OLD", 6);
            v0[15] = 5;
            memcpy(v0 + 16, "hello", 5);
            mig = mig && m17s_put(&S, M17M_T_MSG, id + (uint32_t)round * 5u, 0, v0, 21) == M17S_OK;
        }
        m17s_mount(&S, &D, &C);
        m17m_open(&m, &S);
        mig = mig && m17m_msg_migrate_all(&m) == 5 && m17m_msg_migrate_all(&m) == 0;
    }
    scenario("repeated_schema_migrations", mig && m17s_check(&S) == 0, "50 rounds of v0 records upgraded to v1");
    /* unknown record version is kept, not destroyed */
    uint8_t fut[20];
    memset(fut, 0x77, sizeof(fut));
    m17s_put(&S, M17M_T_MSG, 9999, 200, fut, sizeof(fut));
    m17s_mount(&S, &D, &C);
    m17m_open(&m, &S);
    m17m_msg_t mm;
    bool unk = m17m_msg_get(&m, 9999, &mm) == M17S_ERR_NEWER && m17m_msg_migrate_all(&m) == 0 &&
               m17s_find(&S, M17M_T_MSG, 9999, &in) == M17S_OK && in.ver == 200;
    scenario("unknown_record_version_preserved", unk, "version 200 record: NEWER, never rewritten");
    /* invalid Unicode input is refused; received bytes are sanitized */
    m17m_msg_t bad;
    memset(&bad, 0, sizeof(bad));
    strcpy(bad.peer, "4X1ABC");
    memcpy(bad.text, "\xD7\xA9\xD7", 3);
    bad.text_len = 3;
    bool uni = m17m_msg_add(&m, &bad) == M17S_ERR_INVAL;
    uint8_t fl;
    bad.text_len = (uint16_t)m17m_utf8_sanitize((const uint8_t *)"\xD7\xA9\xD7", 3, bad.text, sizeof(bad.text), &fl);
    uni = uni && m17m_msg_add(&m, &bad) == M17S_OK && (fl & M17M_F_SANITIZED);
    scenario("invalid_unicode_inputs", uni, "refused as is; accepted after sanitizing (U+FFFD)");
    /* long Hebrew strings at the limit */
    memset(&bad, 0, sizeof(bad));
    strcpy(bad.peer, "4X1ABC");
    uint32_t o = 0;
    while (o + 2 <= M17M_TEXT_MAX) {
        memcpy(bad.text + o, "א", 2);
        o += 2;
    }
    bad.text_len = (uint16_t)o;
    bool lh = m17m_msg_add(&m, &bad) == M17S_OK;
    lh = lh && m17m_msg_get(&m, bad.id, &mm) == M17S_OK && mm.text_len == o && m17m_utf8_chars(mm.text, o) == o / 2;
    snprintf(d, sizeof(d), "%u Hebrew letters (%u bytes) round-trip", o / 2, o);
    scenario("long_hebrew_strings", lh, d);
    /* location sharing OFF after restart */
    m17m_loc_sharing(&m, true);
    m17s_mount(&S, &D, &C);
    m17m_open(&m, &S);
    scenario("location_sharing_off_after_restart", !m.loc_sharing, "RAM only; no stored tag can turn it on");
}

int main(int argc, char **argv)
{
    const char *mode = argc > 1 ? argv[1] : "scenarios";
    uint64_t seed = 1, count = 0;
    uint32_t kib = 128;
    const char *json = NULL;
    for (int i = 2; i + 1 < argc; i += 2) {
        if (!strcmp(argv[i], "--seed")) {
            seed = strtoull(argv[i + 1], NULL, 10);
        } else if (!strcmp(argv[i], "--count")) {
            count = strtoull(argv[i + 1], NULL, 10);
        } else if (!strcmp(argv[i], "--json")) {
            json = argv[i + 1];
        } else if (!strcmp(argv[i], "--kib")) {
            kib = (uint32_t)strtoul(argv[i + 1], NULL, 10);
        }
    }
    json_open(json);
    if (!strcmp(mode, "powercut")) {
        run_powercut(seed, count ? count : 1000);
    } else if (!strcmp(mode, "restarts")) {
        run_restarts(seed, count ? count : 1000);
    } else if (!strcmp(mode, "corrupt")) {
        run_corrupt(seed, count ? count : 200);
    } else if (!strcmp(mode, "ops")) {
        run_ops(seed, count ? count : 10000, kib);
    } else if (!strcmp(mode, "capacity")) {
        run_capacity();
    } else if (!strcmp(mode, "scenarios")) {
        run_scenarios();
    } else {
        fprintf(stderr, "unknown mode %s\n", mode);
        return 2;
    }
    if (J) {
        fclose(J);
    }
    m17s_sim_free(&F);
    printf("%s: %s (%d failures)\n", mode, fails ? "FAIL" : "PASS", fails);
    return fails ? 1 : 0;
}
