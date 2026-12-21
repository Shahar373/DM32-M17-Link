/* SPDX-License-Identifier: MIT */
/* Phase 16 location tests (docs/phase16/GPS_INTEGRATION.md). Built twice: as the firmware is (M17L_VD_LOC_V2 0) and
 * with location format B (M17L_VD_LOC_V2 1, host and simulation only). SIMULATION only: synthetic coordinates. */
#include "m17l_msgr.h"
#include "m17l_vd.h"

#include <limits.h>
#include <stdio.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

static void coord(int32_t e7, const char *want)
{
    char t[M17L_VD_COORD_TEXT];
    size_t n = m17l_vd_coord_text(t, sizeof t, e7);
    CHECK(n == strlen(want) && strcmp(t, want) == 0);
    if (strcmp(t, want) != 0)
        printf("  %ld -> '%s', want '%s'\n", (long)e7, t, want);
}

static void test_coord_text(void)
{
    coord(0, "0.0000");
    coord(-5000000, "-0.5000");          /* the Phase 16 bug: -0.5 used to print as 0.5000 */
    coord(-1000, "-0.0001");
    coord(-999, "-0.0000");              /* truncated toward zero, the sign kept: a negative value is never shown as positive */
    coord(5000000, "0.5000");
    coord(-10000000, "-1.0000");
    coord(-15000000, "-1.5000");
    coord(320794123, "32.0794");
    coord(-1799999999, "-179.9999");
    coord(1800000000, "180.0000");
    coord(INT32_MIN, "-214.7483");       /* no overflow, even outside the valid range */
    char small[4];
    CHECK(m17l_vd_coord_text(small, sizeof small, 1) == 0);
    CHECK(m17l_vd_coord_text(NULL, 20, 1) == 0);
}

static void test_v1_body(void)
{
    m17l_vd_msg_t m;
    m17l_vd_location_t l = { -5000000, -1000, 12, 1 }, r;
    memset(&m, 0, sizeof m);
    CHECK(m17l_vd_set_location(&m, &l) && m.len == M17L_VD_LOC_V1_LEN);
    CHECK(m17l_vd_get_location(&m, &r) && r.lat_e7 == l.lat_e7 && r.lon_e7 == l.lon_e7 && r.alt_m == 12 && r.flags == 1);
    /* out of range is refused by the encoder */
    l.lat_e7 = 900000001;
    CHECK(!m17l_vd_set_location(&m, &l));

    /* a 16-byte (format B) body through the full decoder */
    uint8_t enc[M17L_VD_MSG_MAX];
    m17l_vd_msg_t v2, d;
    memset(&v2, 0, sizeof v2);
    v2.type = M17L_VD_LOCATION;
    v2.id = 7;
    v2.len = M17L_VD_LOC_V2_LEN;
    memcpy(v2.body, m.body, M17L_VD_LOC_V1_LEN);
    v2.body[11] = 0x67; v2.body[12] = 0x5A; v2.body[13] = 0x1C; v2.body[14] = 0x00;    /* fix time */
    v2.body[15] = M17L_VD_LOC_SRC_GPS | (2u << 3);
    size_t n = m17l_vd_encode(&v2, enc);
#if M17L_VD_LOC_V2
    CHECK(n > 0 && m17l_vd_decode(enc, n, &d) == (int)n && d.len == M17L_VD_LOC_V2_LEN);
#else
    /* the firmware build: format B is not sent and a received one is dropped as malformed, never misread */
    CHECK(n == 0 || m17l_vd_decode(enc, n, &d) == M17L_VD_E_BODY);
    CHECK(!m17l_vd_get_location(&v2, &r));
#endif
}

#if M17L_VD_LOC_V2
static void test_v2_body(void)
{
    m17l_vd_msg_t m, d;
    m17l_vd_location2_t l, r;
    uint8_t enc[M17L_VD_MSG_MAX];

    memset(&m, 0, sizeof m);
    memset(&l, 0, sizeof l);
    l.loc.lat_e7 = 316000000; l.loc.lon_e7 = -1000; l.loc.alt_m = 0; l.loc.flags = 0;
    l.fix_time = 1796112000u;            /* 2026-12-01T08:00:00Z, synthetic */
    l.src_q = M17L_VD_LOC_SRC_GPS | (2u << 3);
    CHECK(m17l_vd_set_location2(&m, &l) && m.len == M17L_VD_LOC_V2_LEN);
    m.id = 42;
    size_t n = m17l_vd_encode(&m, enc);
    CHECK(n == 8u + M17L_VD_LOC_V2_LEN);  /* 24 bytes on the wire: 4 voice slots (v1: 19 bytes, 3 slots) */
    CHECK(m17l_vd_decode(enc, n, &d) == (int)n);
    CHECK(m17l_vd_get_location2(&d, &r) && r.fix_time == l.fix_time && r.src_q == l.src_q &&
          r.loc.lat_e7 == l.loc.lat_e7 && r.loc.lon_e7 == l.loc.lon_e7);
    /* the v1 view of a v2 body: the coordinates */
    m17l_vd_location_t v1;
    CHECK(m17l_vd_get_location(&d, &v1) && v1.lat_e7 == l.loc.lat_e7);
    /* a v1 body read as v2: fix time unknown, source unknown (never "GPS") */
    m17l_vd_msg_t o;
    memset(&o, 0, sizeof o);
    CHECK(m17l_vd_set_location(&o, &l.loc) && m17l_vd_get_location2(&o, &r) && r.fix_time == 0 &&
          M17L_VD_LOC_SRC(r.src_q) == M17L_VD_LOC_SRC_UNKNOWN);
    /* invalid source, dimension and reserved bits are refused */
    l.src_q = 5;
    CHECK(!m17l_vd_set_location2(&m, &l));
    l.src_q = M17L_VD_LOC_SRC_UNKNOWN;
    CHECK(!m17l_vd_set_location2(&m, &l));
    l.src_q = 3u << 3;
    CHECK(!m17l_vd_set_location2(&m, &l));
    l.src_q = 0x80;
    CHECK(!m17l_vd_set_location2(&m, &l));
    l.src_q = M17L_VD_LOC_SRC_FIXED;
    CHECK(m17l_vd_set_location2(&m, &l));
    l.src_q = M17L_VD_LOC_SRC_HOST | (1u << 3);
    CHECK(m17l_vd_set_location2(&m, &l));
}
#endif

/* ---- position sharing after a restart ---- */

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{ (void)c; (void)dst; (void)type; (void)d; (void)n; return 1; }
static uint64_t f_own(void *c) { (void)c; return 0x123456ull; }
static uint32_t f_now(void *c) { (void)c; return 1000; }
static void f_notify(void *c, const m17l_msg_t *m) { (void)c; (void)m; }
static bool f_loc(void *c, m17l_vd_location_t *o)
{ (void)c; o->lat_e7 = 316000000; o->lon_e7 = 348000000; o->alt_m = 0; o->flags = 0; return true; }
static bool f_bat(void *c, m17l_vd_battery_t *o) { (void)c; (void)o; return false; }
static uint8_t f_why(void *c) { (void)c; return 0; }

static void mk(m17l_msgr_t *m)
{
    m17l_msgr_ops_t ops = {f_send, f_own, f_now, f_notify, f_loc, f_bat, NULL, f_why, NULL, NULL};
    m17l_msgr_init(m, &ops, NULL);
}

static void test_share_location_restart(void)
{
    static m17l_msgr_t a, r;
    static uint8_t img[M17L_MSGR_IMG_MAX];

    mk(&a);
    CHECK(!a.set.share_location);         /* off at start */
    a.set.share_location = true;
    a.set.share_battery = true;
    a.set.receipts = true;
    size_t n = m17l_msgr_save(&a, img, sizeof img);
    CHECK(n > 8 && (img[7] & 1u) == 0);   /* never stored */
    mk(&r);
    CHECK(m17l_msgr_load(&r, img, n));
    CHECK(!r.set.share_location && r.set.share_battery && r.set.receipts);   /* the other settings come back */

    /* an image written by an earlier version, with bit 0 set and a valid CRC: still off */
    img[7] |= 1u;
    uint32_t c = m17l_crc32(img, n - 4);
    img[n - 4] = (uint8_t)(c >> 24); img[n - 3] = (uint8_t)(c >> 16); img[n - 2] = (uint8_t)(c >> 8); img[n - 1] = (uint8_t)c;
    mk(&r);
    r.set.share_location = true;          /* also when it was on before the restore */
    CHECK(m17l_msgr_load(&r, img, n));
    CHECK(!r.set.share_location && r.set.share_battery);
}

int main(void)
{
    test_coord_text();
    test_v1_body();
#if M17L_VD_LOC_V2
    test_v2_body();
#endif
    test_share_location_restart();
    printf("test_m17l_location%s: %d checks, %d failed\n", M17L_VD_LOC_V2 ? " (format B)" : "", checks, fails);
    return fails ? 1 : 0;
}
