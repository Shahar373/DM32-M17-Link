/* SPDX-License-Identifier: MIT */
/* Host tests for firmware/apps/m17l_d1.c, m17l_dt1.c and m17l_rcfg.c (RC2.3 Phase A). HOST only: nothing is sent.
 * The golden vectors are those of the Python reference codecs (PR #66, docs/rc2-2/RC23_FIRMWARE_HANDOFF.md §7). */
#include "m17l_d1.h"
#include "m17l_dt1.h"
#include "m17l_rcfg.h"

#include <stdio.h>
#include <string.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)
#define U M17L_D1_UNKNOWN

static void hex(const uint8_t *b, char *out)
{
    for (int i = 0; i < 12; i++)
        sprintf(out + 2 * i, "%02x", b[i]);
}

static int unhex(const char *s, uint8_t *b)
{
    for (int i = 0; i < 12; i++) {
        unsigned v;
        if (sscanf(s + 2 * i, "%2x", &v) != 1)
            return -1;
        b[i] = (uint8_t)v;
    }
    return 0;
}

static const struct { m17l_d1_t in; const char *hex; } D1V[] = {
    {{M17L_D1_FIX_NONE, 0, 0, U, M17L_D1_ALT_UNKNOWN, U, U, U}, "00000000000001fffffffff0"},
    {{M17L_D1_FIX_3D, 320853000, 347818000, 1, 40, 1390, 27200, 500}, "22da1e68c5deaa08870e3650"},
    {{M17L_D1_FIX_GNSS, -338688000, 1512093000, U, M17L_D1_ALT_UNKNOWN, U, U, U}, "1cfd4bf35c3683fffffffff0"},
    {{M17L_D1_FIX_OTHER, 900000000, 1800000000, 500, -500, 0, 0, 100000}, "37fffffc000001f0000000e0"},
};

static void test_d1_golden(void)
{
    char h[25];
    uint8_t b[12];
    for (size_t i = 0; i < sizeof D1V / sizeof D1V[0]; i++) {
        CHECK(m17l_d1_encode(&D1V[i].in, b) == M17L_D1_OK);
        hex(b, h);
        CHECK(strcmp(h, D1V[i].hex) == 0);
        m17l_d1_rx_t r, r2;
        uint8_t b2[12];
        CHECK(unhex(D1V[i].hex, b2) == 0 && m17l_d1_decode(b2, 12, &r) == M17L_D1_OK);
        /* decode -> encode reproduces the bytes (the quantization is idempotent) */
        m17l_d1_t again = {r.fix, r.lat_e7, r.lon_e7, r.age_s, r.alt_m, r.speed_cmps, r.course_cdeg,
                           r.acc_code == 15 ? U : m17l_d1_acc_bound_cm(r.acc_code)};
        if (r.acc_code == M17L_D1_ACC_WORSE)
            again.acc_cm = 100000;
        CHECK(m17l_d1_encode(&again, b) == M17L_D1_OK && memcmp(b, b2, 12) == 0);
        CHECK(m17l_d1_decode(b, 12, &r2) == M17L_D1_OK && memcmp(&r, &r2, sizeof r) == 0);
    }
    m17l_d1_rx_t r;
    uint8_t b2[12];
    unhex(D1V[1].hex, b2);
    m17l_d1_decode(b2, 12, &r);
    CHECK(r.fix == M17L_D1_FIX_3D && r.lat_e7 == 320852977 && r.lon_e7 == 347817975);
    CHECK(r.age_s == 1 && r.alt_m == 40 && r.speed_cmps == 1400 && r.course_cdeg == 27000 && r.acc_code == 5);
    unhex(D1V[0].hex, b2);
    m17l_d1_decode(b2, 12, &r);
    CHECK(r.fix == 0 && r.lat_e7 == 0 && r.age_s == U && r.alt_m == M17L_D1_ALT_UNKNOWN && r.speed_cmps == U &&
          r.course_cdeg == U && r.acc_code == 15);
    unhex(D1V[3].hex, b2);
    m17l_d1_decode(b2, 12, &r);
    CHECK(r.lat_e7 == 899999946 && r.lon_e7 == -1800000000 && r.age_s == 62 && r.acc_code == M17L_D1_ACC_WORSE);
}

static void test_d1_quantization_and_bounds(void)
{
    CHECK(m17l_d1_rdiv(5, 2) == 2 && m17l_d1_rdiv(7, 2) == 4 && m17l_d1_rdiv(-5, 2) == -2 && m17l_d1_rdiv(-7, 2) == -4);
    CHECK(m17l_d1_rdiv(25, 50) == 0 && m17l_d1_rdiv(75, 50) == 2 && m17l_d1_rdiv(-1, 3) == 0);
    CHECK(m17l_d1_acc_code(100) == 0 && m17l_d1_acc_code(101) == 1 && m17l_d1_acc_code(141) == 1 &&
          m17l_d1_acc_code(142) == 2 && m17l_d1_acc_code(9050) == 13 && m17l_d1_acc_code(9051) == 14 &&
          m17l_d1_acc_code(0) == 0 && m17l_d1_acc_code(U) == 15);
    CHECK(m17l_d1_age_s(5000, 1000) == 4 && m17l_d1_age_s(1000, 0xFFFFF000u) == 5 && /* across the rollover */
          m17l_d1_age_s(1000, 2000) == U);                                             /* a fix in the future */
    uint8_t b[12];
    m17l_d1_rx_t r;
    /* signed edges */
    m17l_d1_t s = {M17L_D1_FIX_GNSS, -900000000, -1800000000, 0, M17L_D1_ALT_UNKNOWN, U, U, U};
    CHECK(m17l_d1_encode(&s, b) == 0 && m17l_d1_decode(b, 12, &r) == 0 && r.lat_e7 == -900000000 &&
          r.lon_e7 == -1800000000);
    s.lat_e7 = -1; s.lon_e7 = 1;                       /* tiny values round to the nearest 0.6 m step: 0 */
    CHECK(m17l_d1_encode(&s, b) == 0 && m17l_d1_decode(b, 12, &r) == 0 && r.lat_e7 == 0 && r.lon_e7 == 0);
    s.lat_e7 = 53645; s.lon_e7 = -107289;              /* one step each: +q 1 and -q 2 */
    CHECK(m17l_d1_encode(&s, b) == 0 && m17l_d1_decode(b, 12, &r) == 0 && r.lat_e7 == 53644 && r.lon_e7 == -107288);
    /* altitude, speed, course edges; 360 deg is 0 */
    m17l_d1_t a = {M17L_D1_FIX_3D, 0, 0, 61, 7688, 12674, 36000, U};   /* 253.48 steps -> 253 */
    CHECK(m17l_d1_encode(&a, b) == 0 && m17l_d1_decode(b, 12, &r) == 0 && r.alt_m == 7688 && r.speed_cmps == 12650 &&
          r.course_cdeg == 0 && r.age_s == 61);
    a.alt_m = -501;                                    /* -0.5 step -> 0 (half even, as Python): -500 m */
    CHECK(m17l_d1_encode(&a, b) == 0 && m17l_d1_decode(b, 12, &r) == 0 && r.alt_m == -500);
    a.alt_m = -502;
    CHECK(m17l_d1_encode(&a, b) == M17L_D1_E_RANGE);
    a.alt_m = 7689;                                    /* (7689 + 500) / 2 = 4094.5 -> 4094 (half even): valid */
    CHECK(m17l_d1_encode(&a, b) == 0);
    a.alt_m = 7690;
    CHECK(m17l_d1_encode(&a, b) == M17L_D1_E_RANGE);
    a.alt_m = 0; a.speed_cmps = 12725;                 /* 254.5 -> 254 */
    CHECK(m17l_d1_encode(&a, b) == 0);
    a.speed_cmps = 12726;
    CHECK(m17l_d1_encode(&a, b) == M17L_D1_E_RANGE);
    a.speed_cmps = 0; a.course_cdeg = 36001;
    CHECK(m17l_d1_encode(&a, b) == M17L_D1_E_RANGE);
}

static void test_d1_malformed(void)
{
    uint8_t b[13] = {0};
    m17l_d1_rx_t r;
    m17l_d1_t ok = D1V[1].in;
    CHECK(m17l_d1_decode(b, 11, &r) == M17L_D1_E_LEN && m17l_d1_decode(b, 13, &r) == M17L_D1_E_LEN &&
          m17l_d1_decode(b, 0, &r) == M17L_D1_E_LEN && m17l_d1_decode(NULL, 12, &r) == M17L_D1_E_ARG &&
          m17l_d1_decode(b, 12, NULL) == M17L_D1_E_ARG);
    b[0] = 0x40;                                        /* version 1 */
    CHECK(m17l_d1_decode(b, 12, &r) == M17L_D1_E_VERSION);
    memset(b, 0, sizeof b);
    b[3] = 0x01;                                        /* no fix with a coordinate bit */
    CHECK(m17l_d1_decode(b, 12, &r) == M17L_D1_E_FIX);
    uint8_t g[12];
    m17l_d1_encode(&ok, g);
    g[10] = (uint8_t)((g[10] & 0x80u) | 72u);          /* course code 72: bits 81..87, the low 7 bits of byte 10 */
    CHECK(m17l_d1_decode(g, 12, &r) == M17L_D1_E_COURSE);
    m17l_d1_encode(&ok, g);
    g[11] |= 0x0Fu;                                     /* reserved bits are ignored */
    m17l_d1_rx_t r1, r2;
    uint8_t h[12];
    m17l_d1_encode(&ok, h);
    CHECK(m17l_d1_decode(g, 12, &r1) == 0 && m17l_d1_decode(h, 12, &r2) == 0 && memcmp(&r1, &r2, sizeof r1) == 0);
    /* the encoder refuses instead of clamping */
    m17l_d1_t e = ok;
    e.fix = 4;
    CHECK(m17l_d1_encode(&e, h) == M17L_D1_E_FIX);
    e = ok; e.fix = M17L_D1_FIX_NONE;
    CHECK(m17l_d1_encode(&e, h) == M17L_D1_E_FIX);
    e = ok; e.lat_e7 = 900000001;
    CHECK(m17l_d1_encode(&e, h) == M17L_D1_E_RANGE);
    e = ok; e.lon_e7 = -1800000001;
    CHECK(m17l_d1_encode(&e, h) == M17L_D1_E_RANGE);
    CHECK(m17l_d1_encode(NULL, h) == M17L_D1_E_ARG);
}

static m17l_dt1_t dt1_unknown(void)
{
    m17l_dt1_t t = {M17L_DT1_ROLE_UNKNOWN, M17L_DT1_UNKNOWN, M17L_DT1_U8_UNKNOWN, M17L_DT1_CHG_UNKNOWN,
                    M17L_DT1_GPS_UNKNOWN, M17L_DT1_U8_UNKNOWN, M17L_DT1_RSSI_NONE, M17L_DT1_RSSI_UNKNOWN,
                    M17L_DT1_UNKNOWN, 0, 0, M17L_DT1_PWR_UNKNOWN, M17L_DT1_UNKNOWN};
    return t;
}

static void test_dt1(void)
{
    uint64_t gw;
    CHECK(m17l_rcfg_callsign("N0GATE", &gw) == 0 && m17l_dt1_tag(gw) == 50700);
    m17l_dt1_t v[4];
    v[0] = dt1_unknown();
    v[1] = dt1_unknown();
    v[1].role = M17L_DT1_ROLE_HANDHELD; v[1].bat_mv = 7420; v[1].bat_pct = 63; v[1].gps = M17L_DT1_GPS_3D;
    v[1].sats = 9; v[1].rssi_kind = M17L_DT1_RSSI_AVG; v[1].rssi_dbm = -97; v[1].rssi_age_s = 42;
    v[1].rssi_tag = m17l_dt1_tag(gw); v[1].caps = M17L_DT1_CAPS_KNOWN;
    v[2] = v[1];
    v[2].tx_power = M17L_DT1_PWR_HIGH; v[2].uptime_s = 3725;
    v[3] = dt1_unknown();
    v[3].role = M17L_DT1_ROLE_GATEWAY; v[3].tx_power = M17L_DT1_PWR_LOW; v[3].uptime_s = 1000000;
    const char *want[4] = {"0fffffffffffc00000003ffe", "12e67fc96142b183003ffffe", "12e67fc96142b183003fd03e",
                           "2fffffffffffc000000007fc"};
    for (int i = 0; i < 4; i++) {
        uint8_t b[12], b2[12];
        char h[25];
        m17l_dt1_t d;
        CHECK(m17l_dt1_encode(&v[i], b) == 0);
        hex(b, h);
        CHECK(strcmp(h, want[i]) == 0);
        CHECK(m17l_dt1_decode(b, 12, &d) == 0 && m17l_dt1_encode(&d, b2) == 0 && memcmp(b, b2, 12) == 0);
    }
    m17l_dt1_t d;
    uint8_t b[12];
    m17l_dt1_encode(&v[2], b);
    m17l_dt1_decode(b, 12, &d);
    CHECK(d.bat_mv == 7420 && d.bat_pct == 63 && d.charging == M17L_DT1_CHG_UNKNOWN && d.rssi_dbm == -97 &&
          d.rssi_age_s == 40 && d.uptime_s == 3720 && d.tx_power == M17L_DT1_PWR_HIGH && d.caps == 0xFF);
    m17l_dt1_encode(&v[3], b);
    m17l_dt1_decode(b, 12, &d);
    CHECK(d.uptime_s == M17L_DT1_UPTIME_LONGER_S && d.rssi_dbm == M17L_DT1_RSSI_UNKNOWN && d.sats == 0xFF);
    /* the firmware's battery view: 0 means "not known"; charging is never measured */
    m17l_dt1_t t = dt1_unknown();
    m17l_dt1_battery(&t, 0, 0);
    CHECK(t.bat_mv == M17L_DT1_UNKNOWN && t.bat_pct == 0xFF && t.charging == M17L_DT1_CHG_UNKNOWN);
    m17l_dt1_battery(&t, 7400, 55);
    CHECK(t.bat_mv == 7400 && t.bat_pct == 55 && t.charging == M17L_DT1_CHG_UNKNOWN);
}

static void patch(uint8_t *b, unsigned off, unsigned w, uint32_t v)
{
    for (unsigned i = 0; i < w; i++) {
        unsigned bit = off + i, byte = bit >> 3, sh = 7u - (bit & 7u);
        b[byte] = (uint8_t)((b[byte] & ~(1u << sh)) | (((v >> (w - 1u - i)) & 1u) << sh));
    }
}

static void test_dt1_malformed(void)
{
    m17l_dt1_t u = dt1_unknown(), d;
    uint8_t b[12];
    /* field offsets: ver 0, role 2, mv 4, pct 16, chg 23, gps 25, sats 27, rssi 32, kind 40, age 42, tag 50,
       caps 66, pwr 82, up 85, reserved 95 */
    static const struct { unsigned off, w; uint32_t v; int err; } BAD[] = {
        {0, 2, 2, M17L_DT1_E_VERSION}, {16, 7, 101, M17L_DT1_E_RANGE}, {16, 7, 126, M17L_DT1_E_RANGE},
        {23, 2, 2, M17L_DT1_E_RANGE}, {40, 2, 2, M17L_DT1_E_RANGE}, {82, 3, 3, M17L_DT1_E_RANGE},
        {82, 3, 6, M17L_DT1_E_RANGE}, {50, 16, 7, M17L_DT1_E_RSSI}, {32, 8, 90, M17L_DT1_E_RSSI},
    };
    for (size_t i = 0; i < sizeof BAD / sizeof BAD[0]; i++) {
        m17l_dt1_encode(&u, b);
        patch(b, BAD[i].off, BAD[i].w, BAD[i].v);
        CHECK(m17l_dt1_decode(b, 12, &d) == BAD[i].err);
    }
    m17l_dt1_t m = u;
    m.rssi_kind = M17L_DT1_RSSI_LAST; m.rssi_dbm = -80; m.rssi_tag = 1;
    m17l_dt1_encode(&m, b);
    patch(b, 50, 16, 0);                              /* a measurement without a tag */
    CHECK(m17l_dt1_decode(b, 12, &d) == M17L_DT1_E_RSSI);
    m17l_dt1_encode(&u, b);
    patch(b, 95, 1, 1);                               /* the reserved bit is ignored */
    patch(b, 66, 16, 0xFF00);                         /* reserved capability bits are dropped */
    CHECK(m17l_dt1_decode(b, 12, &d) == 0 && d.caps == 0);
    CHECK(m17l_dt1_decode(b, 11, &d) == M17L_DT1_E_LEN && m17l_dt1_decode(b, 13, &d) == M17L_DT1_E_LEN);
    /* encoder refusals */
    m17l_dt1_t e;
    e = u; e.role = 4;                           CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RANGE);
    e = u; e.bat_pct = 101;                      CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RANGE);
    e = u; e.sats = 31;                          CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RANGE);
    e = u; e.bat_mv = 40950;                     CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RANGE);
    e = u; e.bat_mv = 40944;                     CHECK(m17l_dt1_encode(&e, b) == 0);
    e = u; e.charging = 2;                       CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RANGE);
    e = u; e.rssi_dbm = -90;                     CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RSSI);
    e = m; e.rssi_tag = 0;                       CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RSSI);
    e = m; e.rssi_dbm = 5;                       CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RANGE);
    e = m; e.rssi_dbm = -255;                    CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RANGE);
    e = m; e.rssi_age_s = 5000;                  CHECK(m17l_dt1_encode(&e, b) == 0 && m17l_dt1_decode(b, 12, &d) == 0 &&
                                                       d.rssi_age_s == M17L_DT1_AGE_OLDER_S);
    e = u; e.caps = 0x100;                       CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_CAPS);
    e = u; e.tx_power = 5;                       CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RANGE);
    e = u; e.rssi_kind = 2;                      CHECK(m17l_dt1_encode(&e, b) == M17L_DT1_E_RANGE);
}

static void test_rcfg(void)
{
    m17l_rcfg_t c;
    m17l_rcfg_defaults(&c);
    CHECK(m17l_rcfg_check(&c) == 0 && c.sharing == M17L_SHARE_OFF && c.loc_format == M17L_LOCFMT_V1 &&
          !c.devtel && m17l_rcfg_dst(&c) == 0);
    c.sharing = M17L_SHARE_DIRECTED;                   /* directed without a Gateway: refused, no broadcast */
    CHECK(m17l_rcfg_check(&c) == M17L_RCFG_E_GATEWAY && m17l_rcfg_dst(&c) == 0);
    c.gateway = M17L_RCFG_BCAST;
    CHECK(m17l_rcfg_check(&c) == M17L_RCFG_E_GATEWAY && m17l_rcfg_dst(&c) == 0);
    c.gateway = 262144000000000ull;                    /* above the plain callsigns ('#' address) */
    CHECK(m17l_rcfg_check(&c) == M17L_RCFG_E_GATEWAY);
    CHECK(m17l_rcfg_callsign(" n0gate ", &c.gateway) == 0 && m17l_rcfg_check(&c) == 0 &&
          m17l_rcfg_dst(&c) == c.gateway && c.gateway != M17L_RCFG_BCAST);
    c.sharing = M17L_SHARE_BROADCAST;
    CHECK(m17l_rcfg_dst(&c) == M17L_RCFG_BCAST);
    uint64_t a;
    CHECK(m17l_rcfg_callsign("@ALL", &a) == M17L_RCFG_E_CALLSIGN && m17l_rcfg_callsign("", &a) == M17L_RCFG_E_CALLSIGN &&
          m17l_rcfg_callsign("ABCDEFGHIJ", &a) == M17L_RCFG_E_CALLSIGN && m17l_rcfg_callsign("A_B", &a) == M17L_RCFG_E_CALLSIGN &&
          m17l_rcfg_callsign("...", &a) == 0 && m17l_rcfg_callsign("A", &a) == 0 && a == 1);
    m17l_rcfg_t d = c;
    d.vehicle_s = 9;                                   CHECK(m17l_rcfg_check(&d) == M17L_RCFG_E_INTERVAL);
    d = c; d.devtel_s = 299;                           CHECK(m17l_rcfg_check(&d) == M17L_RCFG_E_INTERVAL);
    d = c; d.stationary_s = 3601;                      CHECK(m17l_rcfg_check(&d) == M17L_RCFG_E_INTERVAL);
    d = c; d.event_min_s = 5;                          CHECK(m17l_rcfg_check(&d) == M17L_RCFG_E_INTERVAL);
    d = c; d.mode = 3;                                 CHECK(m17l_rcfg_check(&d) == M17L_RCFG_E_ENUM);
    d = c; d.sharing = 3;                              CHECK(m17l_rcfg_check(&d) == M17L_RCFG_E_ENUM);
    CHECK(m17l_rcfg_check(NULL) == M17L_RCFG_E_ARG);
}

int main(void)
{
    test_d1_golden();
    test_d1_quantization_and_bounds();
    test_d1_malformed();
    test_dt1();
    test_dt1_malformed();
    test_rcfg();
    printf("m17l_d1_dt1: %d checks, %d failed\n", checks, fails);
    return fails != 0;
}
