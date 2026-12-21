/* SPDX-License-Identifier: MIT */
/* RC2.3 C4 host tests: the GWS1 decoder against the Python golden vectors (gws1_vectors.h), the receiver-side display
 * rules (never a stale or time-less "connected") and GWS1 receive in m17l_rtel (directed only, peer only, no ACK
 * request, duplicates, delayed reports, Gateway restart). Built twice: with M17L_RC23_GWS1=1 and without it (legacy
 * firmware: a type-10 packet is passed on untouched and the VD decoder refuses it). HOST / SYNTHETIC. */
#include "m17l_rtel.h"
#include "m17l_vd.h"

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
#else
    test_legacy();
#endif
    printf("m17l_gws1%s: %d/%d checks passed\n", M17L_RC23_GWS1 ? "" : " (legacy)", checks - fails, checks);
    return fails ? 1 : 0;
}
