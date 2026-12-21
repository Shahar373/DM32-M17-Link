/* SPDX-License-Identifier: MIT */
/* RC2.3 C4 host tests: the GWS1 decoder against the Python golden vectors (gws1_vectors.h), the receiver-side display
 * rules (never a stale or time-less "connected") and GWS1 receive in m17l_rtel (directed only, peer only, no ACK
 * request, duplicates, delayed reports, Gateway restart). Built twice: with M17L_RC23_GWS1=1 and without it (legacy
 * firmware: a type-10 packet is passed on untouched and the VD decoder refuses it). HOST / SYNTHETIC. */
#include "m17l_rtel.h"
#include "m17l_vd.h"
#include "m17l_d1.h"
#include "m17l_dt1.h"

#include <stdio.h>
#include <string.h>

#include "m17l_gws1.h"
#include "gws1_vectors.h"

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define BCAST 0xFFFFFFFFFFFFull
static const uint64_t ME = 0x0000123456ull, GW = 0x0000ABCDEFull, OTHER = 0x0000777777ull;

static size_t vd(uint8_t *out, uint8_t type, uint8_t flags, uint16_t id, const uint8_t *body, uint8_t n)
{
    size_t k = 0;
    out[k++] = M17L_VD_MAGIC;
    out[k++] = type;
    out[k++] = flags;
    out[k++] = (uint8_t)(id >> 8);
    out[k++] = (uint8_t)id;
    out[k++] = n;
    memcpy(out + k, body, n);
    k += n;
    uint16_t c = m17l_vd_crc(out, k);
    out[k++] = (uint8_t)(c >> 8);
    out[k++] = (uint8_t)c;
    return k;
}

static const gws1_vec_t *vec(const char *name)
{
    for (size_t i = 0; i < sizeof GWS1_VECS / sizeof GWS1_VECS[0]; i++)
        if (strcmp(GWS1_VECS[i].name, name) == 0)
            return &GWS1_VECS[i];
    return NULL;
}

static void test_vectors(void)
{
    for (size_t i = 0; i < sizeof GWS1_VECS / sizeof GWS1_VECS[0]; i++) {
        const gws1_vec_t *v = &GWS1_VECS[i];
        m17l_gws1_t g;
        int e = m17l_gws1_decode(v->b, v->len, &g);
        CHECK(e == v->err);
        if (e != 0 || v->err != 0)
            continue;
        CHECK(g.host == v->f[1] && g.radio == v->f[2] && g.service == v->f[3] && g.internet == v->f[4] &&
              g.telegram == v->f[5] && g.pos_src == v->f[6]);
        CHECK(g.status_age_s == (v->f[7] == 63 ? M17L_GWS1_AGE_UNKNOWN : v->f[7] * 2u));
        CHECK(g.caps == (v->f[8] & M17L_GWS1_CAPS_KNOWN));
        CHECK(g.sw_major == (v->f[9] == 15 ? M17L_GWS1_VER_UNKNOWN : v->f[9]));
        CHECK(g.sw_minor == (v->f[10] == 15 ? M17L_GWS1_VER_UNKNOWN : v->f[10]));
        CHECK(g.boot_epoch == v->f[11]);
    }
    m17l_gws1_t g;
    CHECK(m17l_gws1_decode(NULL, 6, &g) == M17L_GWS1_E_ARG);
    CHECK(m17l_gws1_decode(vec("healthy")->b, 6, NULL) == M17L_GWS1_E_ARG);
}

static void test_view(void)
{
    m17l_gws1_t g;
    CHECK(m17l_gws1_decode(vec("healthy")->b, 6, &g) == 0);          /* measured 10 s before it was built */
    CHECK(m17l_gws1_view(&g, 0, 5) == M17L_GWS1_V_CONNECTED);
    CHECK(m17l_gws1_view(&g, 0, 290) == M17L_GWS1_V_CONNECTED);       /* 300 s: still current */
    CHECK(m17l_gws1_view(&g, 0, 291) == M17L_GWS1_V_STALE);           /* never "connected" once stale */
    CHECK(m17l_gws1_view(&g, 3, 291) == M17L_GWS1_V_STALE);
    CHECK(m17l_gws1_view(&g, 0, UINT32_MAX) == M17L_GWS1_V_UNKNOWN);  /* never received */
    CHECK(m17l_gws1_view(&g, 5, 5) == M17L_GWS1_V_UNKNOWN);           /* no such field */
    CHECK(m17l_gws1_view(NULL, 0, 5) == M17L_GWS1_V_UNKNOWN);
    CHECK(m17l_gws1_decode(vec("host_disconnected")->b, 6, &g) == 0);
    CHECK(m17l_gws1_view(&g, 0, 5) == M17L_GWS1_V_DISCONNECTED);
    CHECK(m17l_gws1_view(&g, 1, 5) == M17L_GWS1_V_DISCONNECTED);
    CHECK(m17l_gws1_view(&g, 3, 5) == M17L_GWS1_V_CONNECTED);
    CHECK(m17l_gws1_decode(vec("telegram_not_configured")->b, 6, &g) == 0);
    CHECK(m17l_gws1_view(&g, 4, 5) == M17L_GWS1_V_NOT_CONFIGURED);
    CHECK(m17l_gws1_view(&g, 3, 5) == M17L_GWS1_V_UNKNOWN);           /* internet never checked */
    CHECK(m17l_gws1_decode(vec("status_age_older")->b, 6, &g) == 0);  /* measurement time not known */
    CHECK(m17l_gws1_view(&g, 0, 5) == M17L_GWS1_V_UNKNOWN);           /* "connected" without a time: not shown */
    CHECK(m17l_gws1_view(&g, 0, 301) == M17L_GWS1_V_STALE);
    CHECK(m17l_gws1_decode(vec("degraded_service")->b, 6, &g) == 0);
    CHECK(m17l_gws1_view(&g, 2, 5) == M17L_GWS1_V_DEGRADED);
    CHECK(m17l_gws1_view(&g, 2, 178) == M17L_GWS1_V_DEGRADED);        /* 122 + 178 = 300 */
    CHECK(m17l_gws1_view(&g, 2, 179) == M17L_GWS1_V_STALE);
    CHECK(m17l_gws1_decode(vec("all_unknown")->b, 6, &g) == 0);
    for (unsigned f = 0; f < 4; f++)
        CHECK(m17l_gws1_view(&g, f, 1) == M17L_GWS1_V_UNKNOWN);
}

#if M17L_RC23_GWS1
static void test_rtel(void)
{
    m17l_rtel_t r;
    m17l_rtel_snap_t s;
    uint8_t m[32], b[6];
    memcpy(b, vec("healthy")->b, 6);
    m17l_rtel_init(&r);
    size_t n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 100, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 1000) == M17L_RTEL_NO_PEER);
    m17l_rtel_set_peer(&r, GW);
    CHECK(m17l_rtel_rx(&r, OTHER, ME, ME, m, n, 1000) == M17L_RTEL_OTHER_SRC);      /* wrong source */
    CHECK(m17l_rtel_rx(&r, GW, OTHER, ME, m, n, 1000) == M17L_RTEL_NOT_FOR_US);     /* wrong destination */
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 1000) == M17L_RTEL_NOT_FOR_US);     /* broadcast: directed only */
    CHECK(m17l_rtel_rx(&r, GW, ME, 0, m, n, 1000) == M17L_RTEL_NOT_FOR_US);         /* own address unknown */
    m17l_rtel_snapshot(&r, ME, 1000, &s);
    CHECK(!s.have_gws1 && s.gws1_rx_age_s == M17L_RTEL_UNKNOWN);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 1000) == M17L_RTEL_GWS1);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 2000) == M17L_RTEL_DUP);
    m17l_rtel_snapshot(&r, ME, 61000, &s);
    CHECK(s.have_gws1 && s.gws1_rx_age_s == 60 && !s.gws1_restarted);
    CHECK(m17l_gws1_view(&s.gws1, 0, s.gws1_rx_age_s) == M17L_GWS1_V_CONNECTED);
    m17l_rtel_snapshot(&r, ME, 1000 + 291000, &s);
    CHECK(m17l_gws1_view(&s.gws1, 0, s.gws1_rx_age_s) == M17L_GWS1_V_STALE);     /* stale: not connected */
    /* a newer report with the internet down, then the delayed older one: the newer stays */
    memcpy(b, vec("internet_down")->b, 6);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 101, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 3000) == M17L_RTEL_GWS1);
    memcpy(b, vec("healthy")->b, 6);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 99, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 4000) == M17L_RTEL_OLDER);
    m17l_rtel_snapshot(&r, ME, 4000, &s);
    CHECK(s.gws1.internet == M17L_GWS1_H_DOWN);
    /* an ACK request or a VD destination field: malformed, never acknowledged */
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, M17L_VD_F_ACKREQ, 102, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 5000) == M17L_RTEL_MALFORMED);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 102, b, 6);
    m[n - 1] ^= 1u;
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 5000) == M17L_RTEL_MALFORMED);        /* CRC */
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n - 3, 5000) == M17L_RTEL_TRUNCATED);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 102, vec("version_1")->b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 5000) == M17L_RTEL_BAD_VERSION);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 102, vec("pos_src_7")->b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 5000) == M17L_RTEL_MALFORMED);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 102, vec("long_7")->b, 7);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 5000) == M17L_RTEL_MALFORMED);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 102, vec("reserved_bits_set")->b, 6);   /* tolerated */
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 5000) == M17L_RTEL_GWS1);
    /* Gateway restart: a new boot epoch is accepted even with a lower id, and flagged */
    memcpy(b, vec("status_age_older")->b, 6);                                       /* epoch 4 (was 3) */
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 1, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 6000) == M17L_RTEL_GWS1);
    m17l_rtel_snapshot(&r, ME, 6000, &s);
    CHECK(s.gws1_restarted && s.gws1.boot_epoch == 4);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 2, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 7000) == M17L_RTEL_GWS1);
    m17l_rtel_snapshot(&r, ME, 7000, &s);
    CHECK(!s.gws1_restarted);
    /* a new peer forgets the old Gateway's status (handheld reconfigured or restarted: RAM only) */
    m17l_rtel_set_peer(&r, OTHER);
    m17l_rtel_snapshot(&r, ME, 7000, &s);
    CHECK(!s.have_gws1);
    m17l_rtel_init(&r);                                                              /* handheld restart */
    m17l_rtel_snapshot(&r, ME, 7000, &s);
    CHECK(!s.have_gws1 && r.c.n[M17L_RTEL_GWS1] == 0);
}
/* C4B: delayed reports, repeats and the 4-bit boot epoch, with a Gateway that numbers its reports in one sequence */
static void test_order(void)
{
    m17l_rtel_t r;
    m17l_rtel_snap_t s;
    m17l_gws1_t g;
    uint8_t m[32], first[32], b[6];
    memcpy(b, vec("healthy")->b, 6);
    CHECK(m17l_gws1_decode(b, 6, &g) == 0 && g.boot_epoch == 3);
    m17l_rtel_init(&r);
    m17l_rtel_set_peer(&r, GW);
    size_t n = vd(first, M17L_GWS1_VD_TYPE_PROPOSED, 0, 200, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, first, n, 1000) == M17L_RTEL_GWS1);
    /* the same packet again and again, for 3 hours: it never becomes newer than its first reception */
    for (uint32_t t = 60000u; t <= 10800000u; t += 60000u)
        CHECK(m17l_rtel_rx(&r, GW, ME, ME, first, n, t) == M17L_RTEL_DUP);
    m17l_rtel_snapshot(&r, ME, 10801000u, &s);
    CHECK(s.gws1_rx_age_s == 10800u && m17l_gws1_view(&s.gws1, 0, s.gws1_rx_age_s) == M17L_GWS1_V_STALE);
    /* after that silence any order is taken (a Gateway that lost its database), and the id order holds again */
    uint32_t t0 = 10802000u;
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 7, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, t0) == M17L_RTEL_GWS1);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, first, vd(first, M17L_GWS1_VD_TYPE_PROPOSED, 0, 5, b, 6), t0 + 1000u) ==
          M17L_RTEL_OLDER);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, first, n, t0 + M17L_RTEL_GWS1_RESYNC_MS - 1u) == M17L_RTEL_OLDER);
    /* the id wraps 65535 -> 1 */
    m17l_rtel_init(&r);
    m17l_rtel_set_peer(&r, GW);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 65535, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 1000) == M17L_RTEL_GWS1);
    n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, 1, b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 2000) == M17L_RTEL_GWS1);
    /* 40 Gateway restarts: the epoch wraps at 16 twice, each start is taken and flagged; a delayed report of the
     * start before is refused */
    uint16_t id = 2;
    for (unsigned k = 1; k <= 40u; k++) {
        uint8_t old[32];
        size_t on = vd(old, M17L_GWS1_VD_TYPE_PROPOSED, 0, id++, b, 6);          /* never arrived in time */
        unsigned ep = (3u + k) & 15u;                  /* bits 37..40 of the body */
        b[4] = (uint8_t)((b[4] & 0xF8u) | (ep >> 1));
        b[5] = (uint8_t)((b[5] & 0x7Fu) | ((ep & 1u) << 7));
        CHECK(m17l_gws1_decode(b, 6, &g) == 0 && g.boot_epoch == ((3u + k) & 15u));
        n = vd(m, M17L_GWS1_VD_TYPE_PROPOSED, 0, id++, b, 6);
        CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 2000u + k * 30000u) == M17L_RTEL_GWS1);
        m17l_rtel_snapshot(&r, ME, 2000u + k * 30000u, &s);
        CHECK(s.gws1_restarted && s.gws1.boot_epoch == ((3u + k) & 15u));
        CHECK(m17l_rtel_rx(&r, GW, ME, ME, old, on, 3000u + k * 30000u) == M17L_RTEL_OLDER);
    }
    /* DT1: repeats never refresh, a slightly lower id is delayed, a far one is a sender that started again */
    static const uint8_t dt[M17L_DT1_LEN] = {0x12, 0xcd, 0x63, 0xc6, 0x69, 0x03, 0xf7, 0xb9, 0x00, 0x3f, 0xd0, 0x04};
    m17l_dt1_t d;                                              /* the body of the first C2 golden DT1 packet */
    CHECK(m17l_dt1_decode(dt, M17L_DT1_LEN, &d) == 0);
    m17l_rtel_init(&r);
    m17l_rtel_set_peer(&r, GW);
    n = vd(first, M17L_DT1_VD_TYPE_PROPOSED, 0, 500, dt, M17L_DT1_LEN);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, first, n, 1000) == M17L_RTEL_DT1);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, first, n, 901000u + 5000u) == M17L_RTEL_DUP);
    m17l_rtel_snapshot(&r, ME, 906000u, &s);
    CHECK(s.dt1_stale);
    n = vd(m, M17L_DT1_VD_TYPE_PROPOSED, 0, 510, dt, M17L_DT1_LEN);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 907000u) == M17L_RTEL_DT1);
    n = vd(m, M17L_DT1_VD_TYPE_PROPOSED, 0, 505, dt, M17L_DT1_LEN);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 908000u) == M17L_RTEL_OLDER);
    n = vd(m, M17L_DT1_VD_TYPE_PROPOSED, 0, 40, dt, M17L_DT1_LEN);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 909000u) == M17L_RTEL_DT1);
    /* D1 of a typed-in Gateway position: no fix time (unknown stays unknown), current by reception for 900 s */
    m17l_d1_t p;
    uint8_t pb[M17L_D1_LEN];
    memset(&p, 0, sizeof p);
    p.fix = M17L_D1_FIX_OTHER;
    p.lat_e7 = 320800000;
    p.lon_e7 = 347800000;
    p.age_s = p.speed_cmps = p.course_cdeg = p.acc_cm = M17L_D1_UNKNOWN;
    CHECK(m17l_d1_encode(&p, pb) == 0);
    n = vd(m, M17L_VD_LOCATION, 0, 41, pb, M17L_D1_LEN);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 910000u) == M17L_RTEL_D1);
    m17l_rtel_snapshot(&r, ME, 910000u + 900000u, &s);
    CHECK(s.have_d1 && !s.d1_stale && s.d1_fix_age_s == M17L_RTEL_UNKNOWN);
    m17l_rtel_snapshot(&r, ME, 910000u + 901000u, &s);
    CHECK(s.d1_stale);
}
#else
static void test_legacy(void)
{
    /* legacy firmware: the receiver does not claim type 10 and the VD decoder refuses it, so nothing shows it */
    m17l_rtel_t r;
    uint8_t m[32];
    m17l_rtel_init(&r);
    m17l_rtel_set_peer(&r, GW);
    size_t n = vd(m, 10u, 0, 100, vec("healthy")->b, 6);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 1000) == M17L_RTEL_PASS);
    CHECK(m17l_rtel_rx(&r, OTHER, BCAST, ME, m, n, 1000) == M17L_RTEL_PASS);
    m17l_vd_msg_t msg;
    CHECK(m17l_vd_decode(m, n, &msg) < 0);
}
#endif

int main(void)
{
    test_vectors();
    test_view();
#if M17L_RC23_GWS1
    test_rtel();
    test_order();
#else
    test_legacy();
#endif
    printf("m17l_gws1%s: %d/%d checks passed\n", M17L_RC23_GWS1 ? "" : " (legacy)", checks - fails, checks);
    return fails ? 1 : 0;
}
