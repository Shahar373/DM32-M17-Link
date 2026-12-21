/* SPDX-License-Identifier: MIT */
/* Host tests for RC2.3 Phase B (docs/rc2-3/PHASE_B.md): the data-source adapters (m17l_rsrc), the D1 / DT1 receiver
 * (m17l_rtel), the dry-run policy (m17l_rdry) and their binding into the apps service (M17L_RC23). HOST / SIMULATION:
 * synthetic inputs and a fake radio; nothing transmits. Built with M17L_RC23=1 (and the POSREP / reliable switches of
 * the experimental profile). */
#include "m17l_apps.h"
#include "m17l_rdry.h"
#include "m17l_rsrc.h"
#include "m17l_rtel.h"
#include "m17l_vd.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if !M17L_RC23
#error "build with -DM17L_RC23=1"
#endif

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define BCAST 0xFFFFFFFFFFFFull
static uint64_t ME, GW, OTHER;

/* ---------------------------------------------------------------- helpers */
static m17l_rsrc_pos_t pos_fix(uint32_t fix_ms)
{
    m17l_rsrc_pos_t p;
    memset(&p, 0, sizeof p);
    p.have = p.receiver = true;
    p.lat_e7 = 320852977;
    p.lon_e7 = 347817975;
    p.alt_m = 40;
    p.speed_kmh = 50;
    p.course_deg = 270;
    p.fix_ms = fix_ms;
    p.gps_on = true;
    p.sats = 9;
    p.hdop10 = 12;
    p.gsa_mode = 3;
    return p;
}

static m17l_rsrc_dev_t dev_none(void)
{
    m17l_rsrc_dev_t d;
    memset(&d, 0, sizeof d);
    d.rssi_last = M17L_RSRC_RSSI_NONE;
    return d;
}

/* a VD message by hand (m17l_vd_encode refuses D1 / DT1 bodies: that is the legacy behaviour kept) */
static size_t vd(uint8_t *out, uint8_t type, uint8_t flags, uint16_t id, uint64_t dst, const uint8_t *body, uint8_t n)
{
    size_t k = 0;
    out[k++] = M17L_VD_MAGIC;
    out[k++] = type;
    out[k++] = flags;
    out[k++] = (uint8_t)(id >> 8);
    out[k++] = (uint8_t)id;
    if (flags & M17L_VD_F_DST)
        for (int i = 5; i >= 0; i--)
            out[k++] = (uint8_t)(dst >> (8 * i));
    out[k++] = n;
    memcpy(out + k, body, n);
    k += n;
    uint16_t c = m17l_vd_crc(out, k);
    out[k++] = (uint8_t)(c >> 8);
    out[k++] = (uint8_t)c;
    return k;
}

static void d1_body(uint8_t b[12], uint32_t age_s)
{
    m17l_d1_t d = { M17L_D1_FIX_3D, 320852977, 347817975, age_s, 40, 1400, 27000, 500 };
    CHECK(m17l_d1_encode(&d, b) == M17L_D1_OK);
}

static void dt1_body(uint8_t b[12], uint64_t measured)
{
    m17l_dt1_t t;
    memset(&t, 0, sizeof t);
    t.role = M17L_DT1_ROLE_GATEWAY;
    m17l_dt1_battery(&t, 7400, 0);               /* % unknown */
    t.charging = M17L_DT1_CHG_UNKNOWN;
    t.gps = M17L_DT1_GPS_UNKNOWN;
    t.sats = M17L_DT1_U8_UNKNOWN;
    t.rssi_kind = M17L_DT1_RSSI_LAST;
    t.rssi_dbm = -97;
    t.rssi_age_s = 8;
    t.rssi_tag = m17l_dt1_tag(measured);
    t.caps = M17L_DT1_CAP_LOC_D1 | M17L_DT1_CAP_DT1;
    t.tx_power = M17L_DT1_PWR_UNKNOWN;
    t.uptime_s = M17L_DT1_UNKNOWN;
    CHECK(m17l_dt1_encode(&t, b) == M17L_DT1_OK);
}

/* ---------------------------------------------------------------- data-source adapters */
static void test_sources(void)
{
    /* km/h (the position service's unit, RMC knots x 1.852 rounded) to cm/s */
    CHECK(m17l_rsrc_kmh_to_cmps(0) == 0);
    CHECK(m17l_rsrc_kmh_to_cmps(1) == 28);
    CHECK(m17l_rsrc_kmh_to_cmps(36) == 1000);
    CHECK(m17l_rsrc_kmh_to_cmps(M17L_RSRC_U16_NONE) == M17L_D1_UNKNOWN);
    CHECK(m17l_rsrc_kmh_to_cmps(0xFFFE) == (0xFFFEu * 250u + 4u) / 9u);

    m17l_d1_t d;
    m17l_rsrc_pos_t p = pos_fix(1000);
    m17l_rsrc_d1(&p, 3500, &d);
    CHECK(d.fix == M17L_D1_FIX_3D && d.lat_e7 == 320852977 && d.lon_e7 == 347817975 && d.age_s == 2);
    CHECK(d.alt_m == 40 && d.speed_cmps == 1389 && d.course_cdeg == 27000);
    CHECK(d.acc_cm == M17L_D1_UNKNOWN);          /* HDOP is not an error measurement (M17L_RSRC_ACC_FROM_HDOP 0) */
    p.gsa_mode = 2;
    m17l_rsrc_d1(&p, 3500, &d);
    CHECK(d.fix == M17L_D1_FIX_GNSS);
    p.gsa_mode = 0;                              /* no GSA: the dimension is not known */
    m17l_rsrc_d1(&p, 3500, &d);
    CHECK(d.fix == M17L_D1_FIX_GNSS);
    /* typed-in or host positions are never a fix of ours; no position at all neither */
    p.receiver = false;
    m17l_rsrc_d1(&p, 3500, &d);
    CHECK(d.fix == M17L_D1_FIX_NONE && d.lat_e7 == 0 && d.lon_e7 == 0 && d.age_s == M17L_D1_UNKNOWN &&
          d.speed_cmps == M17L_D1_UNKNOWN && d.alt_m == M17L_D1_ALT_UNKNOWN);
    p.receiver = true;
    p.have = false;
    m17l_rsrc_d1(&p, 3500, &d);
    CHECK(d.fix == M17L_D1_FIX_NONE);
    /* boundaries: altitude field -500..7688 m, else unknown (never clamped) */
    p = pos_fix(1000);
    int32_t alts[] = { -500, 7688, -501, 7689, M17L_RSRC_ALT_NONE, 0 };
    bool known[] = { true, true, false, false, false, true };
    for (unsigned i = 0; i < 6; i++) {
        p.alt_m = alts[i];
        m17l_rsrc_d1(&p, 1000, &d);
        CHECK((d.alt_m != M17L_D1_ALT_UNKNOWN) == known[i]);
    }
    /* invalid speed / course: unknown, not guessed */
    p = pos_fix(1000);
    p.speed_kmh = M17L_RSRC_U16_NONE;
    p.course_deg = M17L_RSRC_U16_NONE;
    m17l_rsrc_d1(&p, 1000, &d);
    CHECK(d.speed_cmps == M17L_D1_UNKNOWN && d.course_cdeg == M17L_D1_UNKNOWN);
    p.speed_kmh = 459;                           /* 12750 cm/s: over the field's 254 x 0.5 m/s */
    p.course_deg = 360;                          /* not 0..359 */
    m17l_rsrc_d1(&p, 1000, &d);
    CHECK(d.speed_cmps == M17L_D1_UNKNOWN && d.course_cdeg == M17L_D1_UNKNOWN);
    p.speed_kmh = 458;
    p.course_deg = 359;
    m17l_rsrc_d1(&p, 1000, &d);
    CHECK(d.speed_cmps == 12722 && d.course_cdeg == 35900);
    /* missing GPS: a fix time in the future (clock confusion) is no age */
    p = pos_fix(5000);
    m17l_rsrc_d1(&p, 4000, &d);
    CHECK(d.age_s == M17L_D1_UNKNOWN);
    /* clock rollover: the fix before the wrap, now after it */
    p = pos_fix(0xFFFFF000u);
    m17l_rsrc_d1(&p, 0x00000BB8u, &d);
    CHECK(d.age_s == 7);
    /* everything the adapter makes encodes (no E_RANGE): random raw values */
    srand(3);
    for (int i = 0; i < 20000; i++) {
        m17l_rsrc_pos_t r;
        memset(&r, 0, sizeof r);
        r.have = rand() % 8 != 0;
        r.receiver = rand() % 8 != 0;
        r.lat_e7 = (int32_t)(rand() % 1800000001) - 900000000;
        r.lon_e7 = (int32_t)(((int64_t)rand() * 2 + rand() % 2) % 3600000000LL - 1800000000LL);
        r.alt_m = rand() % 5 == 0 ? (int32_t)M17L_RSRC_ALT_NONE : (int32_t)(rand() % 20000) - 2000;
        r.speed_kmh = (uint16_t)(rand() % 6 == 0 ? (int)M17L_RSRC_U16_NONE : rand() % 700);
        r.course_deg = (uint16_t)(rand() % 6 == 0 ? (int)M17L_RSRC_U16_NONE : rand() % 400);
        r.fix_ms = (uint32_t)rand();
        r.gps_on = rand() % 2;
        r.sats = (uint8_t)(rand() % 40);
        r.gsa_mode = (uint8_t)(rand() % 4);
        uint8_t b[12];
        m17l_rsrc_d1(&r, (uint32_t)rand(), &d);
        if (d.fix == M17L_D1_FIX_NONE)
            continue;
        CHECK(m17l_d1_encode(&d, b) == M17L_D1_OK);
    }

    /* the policy's input */
    m17l_rpol_in_t in;
    m17l_rsrc_dev_t dv = dev_none();
    p = pos_fix(1000);
    m17l_rsrc_rpol_in(&p, &dv, 2000, false, &in);
    CHECK(in.fix && in.fix_ms == 1000 && in.speed_cmps == 1389 && in.course_cdeg == 27000 && !in.busy &&
          in.battery == M17L_BAT_OK);
    p.receiver = false;
    m17l_rsrc_rpol_in(&p, &dv, 2000, true, &in);
    CHECK(!in.fix && in.speed_cmps == M17L_RPOL_UNKNOWN && in.course_cdeg == M17L_RPOL_UNKNOWN && in.busy);
    /* battery level: 0 % and > 100 % are "not known", never a low battery */
    uint8_t pct[] = { 0, 1, 10, 11, 20, 21, 100, 101 };
    uint8_t lvl[] = { M17L_BAT_OK, M17L_BAT_CRITICAL, M17L_BAT_CRITICAL, M17L_BAT_LOW, M17L_BAT_LOW, M17L_BAT_OK,
                      M17L_BAT_OK, M17L_BAT_OK };
    for (unsigned i = 0; i < 8; i++)
        CHECK(m17l_rsrc_bat_level(pct[i]) == lvl[i]);

    /* configured TX power: the five-level table only; any other table or index is unknown */
    CHECK(m17l_rsrc_tx_power(0, 5) == M17L_DT1_PWR_LOW && m17l_rsrc_tx_power(1, 5) == M17L_DT1_PWR_LOW);
    CHECK(m17l_rsrc_tx_power(2, 5) == M17L_DT1_PWR_MEDIUM);
    CHECK(m17l_rsrc_tx_power(3, 5) == M17L_DT1_PWR_HIGH && m17l_rsrc_tx_power(4, 5) == M17L_DT1_PWR_HIGH);
    CHECK(m17l_rsrc_tx_power(5, 5) == M17L_DT1_PWR_UNKNOWN && m17l_rsrc_tx_power(0, 3) == M17L_DT1_PWR_UNKNOWN &&
          m17l_rsrc_tx_power(0, 0) == M17L_DT1_PWR_UNKNOWN);

    /* uptime across two 49.7-day wraps of hal_millis */
    m17l_rsrc_up_t up;
    memset(&up, 0, sizeof up);
    CHECK(m17l_rsrc_uptime_s(&up, 5000) == 5);
    CHECK(m17l_rsrc_uptime_s(&up, 0xFFFFFC18u) == 4294966);
    CHECK(m17l_rsrc_uptime_s(&up, 1000) == 4294968);          /* wrapped: 2^32 ms + 1 s */
    CHECK(m17l_rsrc_uptime_s(&up, 0x80000000u) == 4294967 + 2147483);
    CHECK(m17l_rsrc_uptime_s(&up, 0) == 8589934);              /* the second wrap */

    /* DT1 from the sources */
    m17l_dt1_t t;
    uint8_t b[12];
    p = pos_fix(1000);
    dv = dev_none();
    dv.bat_mv = 7400;
    dv.bat_pct = 0;
    dv.power_idx = 2;
    dv.power_count = 5;
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, M17L_DT1_CAP_DT1 | 0x100u, 3600, 2000, &t);
    CHECK(t.charging == M17L_DT1_CHG_UNKNOWN);                 /* no charging source on the radio */
    CHECK(t.bat_mv == 7400 && t.bat_pct == M17L_DT1_U8_UNKNOWN);
    dv.bat_mv = 40941;                                          /* over the field: unknown, not clamped */
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, 0, 2000, &t);
    CHECK(t.bat_mv == M17L_DT1_UNKNOWN);
    dv.bat_mv = 40940;
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, 0, 2000, &t);
    CHECK(t.bat_mv == 40940 && m17l_dt1_encode(&t, b) == M17L_DT1_OK);
    dv.bat_mv = 7400;
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, M17L_DT1_CAP_DT1 | 0x100u, 3600, 2000, &t);
    CHECK(t.gps == M17L_DT1_GPS_3D && t.sats == 9 && t.tx_power == M17L_DT1_PWR_MEDIUM && t.uptime_s == 3600);
    CHECK(t.caps == M17L_DT1_CAP_DT1);                          /* reserved capability bits dropped */
    CHECK(t.rssi_kind == M17L_DT1_RSSI_NONE && t.rssi_dbm == M17L_DT1_RSSI_UNKNOWN && t.rssi_tag == 0);
    p.sats = 0;                                                 /* before the first GGA */
    p.receiver = false;
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, M17L_DT1_UNKNOWN, 2000, &t);
    CHECK(t.sats == M17L_DT1_U8_UNKNOWN && t.gps == M17L_DT1_GPS_NO_FIX);
    p.sats = 31;
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, M17L_DT1_UNKNOWN, 2000, &t);
    CHECK(t.sats == M17L_DT1_U8_UNKNOWN);                       /* does not fit: unknown, not 30 */
    p.gps_on = false;
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, M17L_DT1_UNKNOWN, 2000, &t);
    CHECK(t.gps == M17L_DT1_GPS_UNKNOWN && t.sats == M17L_DT1_U8_UNKNOWN);
    /* RSSI: only the configured peer's, from the link-quality record */
    dv.peer = GW;
    dv.lq_have = true;
    dv.rssi_last = -97;
    dv.heard_ms = 1000;
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, M17L_DT1_UNKNOWN, 13500, &t);
    CHECK(t.rssi_kind == M17L_DT1_RSSI_LAST && t.rssi_dbm == -97 && t.rssi_age_s == 12 &&
          t.rssi_tag == m17l_dt1_tag(GW));
    CHECK(m17l_dt1_encode(&t, b) == M17L_DT1_OK);
    dv.heard_ms = 20000;                                        /* "heard" in the future: no age, no RSSI */
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, M17L_DT1_UNKNOWN, 13500, &t);
    CHECK(t.rssi_kind == M17L_DT1_RSSI_NONE);
    dv.heard_ms = 1000;
    dv.rssi_last = 3;                                           /* outside -254..0 dBm */
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, M17L_DT1_UNKNOWN, 13500, &t);
    CHECK(t.rssi_kind == M17L_DT1_RSSI_NONE);
    dv.rssi_last = M17L_RSRC_RSSI_NONE;
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, M17L_DT1_UNKNOWN, 13500, &t);
    CHECK(t.rssi_kind == M17L_DT1_RSSI_NONE);
    dv.rssi_last = -97;
    dv.lq_have = false;
    m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, M17L_DT1_UNKNOWN, 13500, &t);
    CHECK(t.rssi_kind == M17L_DT1_RSSI_NONE);
    /* an address whose tag is 0 cannot be sent as a measurement: none (search a range for one) */
    uint64_t zero = 0;
    for (uint64_t a = 1; a < 4000000u && zero == 0; a++)
        if (m17l_dt1_tag(a) == 0)
            zero = a;
    if (zero != 0) {
        dv.peer = zero;
        dv.lq_have = true;
        m17l_rsrc_dt1(&p, &dv, M17L_DT1_ROLE_HANDHELD, 0, M17L_DT1_UNKNOWN, 13500, &t);
        CHECK(t.rssi_kind == M17L_DT1_RSSI_NONE);
    }
    CHECK(zero != 0);
    /* random sources: every DT1 encodes */
    for (int i = 0; i < 20000; i++) {
        m17l_rsrc_pos_t r = pos_fix((uint32_t)rand());
        r.have = rand() % 2;
        r.gps_on = rand() % 2;
        r.sats = (uint8_t)(rand() % 40);
        r.gsa_mode = (uint8_t)(rand() % 4);
        m17l_rsrc_dev_t x = dev_none();
        x.bat_mv = (uint16_t)rand();
        x.bat_pct = (uint8_t)rand();
        x.power_idx = (uint8_t)(rand() % 7);
        x.power_count = (uint8_t)(rand() % 2 ? 5 : rand() % 8);
        x.peer = rand() % 4 ? GW : 0;
        x.lq_have = rand() % 2;
        x.rssi_last = (int16_t)(rand() % 400 - 300);
        x.heard_ms = (uint32_t)rand();
        m17l_rsrc_dt1(&r, &x, (uint8_t)(rand() % 4), (uint16_t)rand(), (uint32_t)rand(), (uint32_t)rand(), &t);
        CHECK(m17l_dt1_encode(&t, b) == M17L_DT1_OK);
    }
}

/* ---------------------------------------------------------------- receiver */
static void test_receiver(void)
{
    m17l_rtel_t r;
    m17l_rtel_snap_t s;
    uint8_t m[64], b[12], v1[11];
    size_t n;
    m17l_rtel_init(&r);
    d1_body(b, 3);

    /* no peer configured (the state after every start): nothing is kept */
    n = vd(m, M17L_VD_LOCATION, 0, 1, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 1000) == M17L_RTEL_NO_PEER);
    m17l_rtel_snapshot(&r, ME, 1000, &s);
    CHECK(!s.have_d1 && !s.have_dt1 && s.d1_stale && s.dt1_stale);
    m17l_rtel_set_peer(&r, GW);

    /* legacy: v1 (11 bytes) and format B (16 bytes) pass on untouched; other VD types too */
    memset(v1, 0, sizeof v1);
    n = vd(m, M17L_VD_LOCATION, 0, 2, 0, v1, 11);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 1000) == M17L_RTEL_PASS);
    uint8_t v2[16] = { 0 };
    n = vd(m, M17L_VD_LOCATION, 0, 3, 0, v2, 16);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 1000) == M17L_RTEL_PASS);
    n = vd(m, M17L_VD_TEXT, 0, 4, 0, (const uint8_t *)"hi", 2);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 1000) == M17L_RTEL_PASS);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, (const uint8_t *)"\x05hello", 6, 1000) == M17L_RTEL_PASS);
    CHECK(r.c.n[M17L_RTEL_PASS] == 1);                   /* one v1 position counted as legacy */

    /* a valid D1 from the peer, to broadcast */
    n = vd(m, M17L_VD_LOCATION, 0, 10, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 1000) == M17L_RTEL_D1);
    m17l_rtel_snapshot(&r, ME, 6000, &s);
    CHECK(s.have_d1 && s.d1.fix == M17L_D1_FIX_3D && s.d1.lat_e7 == 320852977 && s.d1.alt_m == 40);
    CHECK(s.d1_rx_age_s == 5 && s.d1_fix_age_s == 8 && !s.d1_stale);
    /* duplicates: the same message again (a repeat) is dropped; the same id with other content is new */
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 2000) == M17L_RTEL_DUP);
    d1_body(b, 1);
    n = vd(m, M17L_VD_LOCATION, 0, 10, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 3000) == M17L_RTEL_D1);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 3000u + M17L_RTEL_DUP_MS) == M17L_RTEL_D1);  /* 600 s on: new */
    /* out of order: a fix older than the one held */
    d1_body(b, 30);
    n = vd(m, M17L_VD_LOCATION, 0, 11, 0, b, 12);
    m17l_rtel_init(&r);
    m17l_rtel_set_peer(&r, GW);
    d1_body(b, 2);
    n = vd(m, M17L_VD_LOCATION, 0, 20, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 10000) == M17L_RTEL_D1);
    d1_body(b, 30);
    n = vd(m, M17L_VD_LOCATION, 0, 21, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 11000) == M17L_RTEL_OLDER);
    d1_body(b, 3);                                       /* 1 s newer within the slack: accepted */
    n = vd(m, M17L_VD_LOCATION, 0, 22, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 11000) == M17L_RTEL_D1);
    /* stale: 120 s after the fix */
    m17l_rtel_snapshot(&r, ME, 11000 + 117000, &s);
    CHECK(!s.d1_stale && s.d1_fix_age_s == 120);
    m17l_rtel_snapshot(&r, ME, 11000 + 118000, &s);
    CHECK(s.d1_stale);
    /* an unknown age: stored, but its fix age is unknown and it is shown stale */
    {
        m17l_d1_t d = { M17L_D1_FIX_GNSS, 1, 2, M17L_D1_UNKNOWN, M17L_D1_ALT_UNKNOWN, M17L_D1_UNKNOWN,
                        M17L_D1_UNKNOWN, M17L_D1_UNKNOWN };
        CHECK(m17l_d1_encode(&d, b) == 0);
        n = vd(m, M17L_VD_LOCATION, 0, 23, 0, b, 12);
        CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 12000) == M17L_RTEL_D1);
        m17l_rtel_snapshot(&r, ME, 12000, &s);
        CHECK(s.d1_fix_age_s == M17L_RTEL_UNKNOWN && s.d1_stale && s.d1.alt_m == M17L_D1_ALT_UNKNOWN &&
              s.d1.speed_cmps == M17L_D1_UNKNOWN && s.d1.acc_code == M17L_D1_ACC_CODE_UNKNOWN);
    }

    /* destination filtering: the LSF's, or the VD's own when F_DST */
    d1_body(b, 2);
    n = vd(m, M17L_VD_LOCATION, 0, 30, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 13000) == M17L_RTEL_D1);          /* directed to us */
    n = vd(m, M17L_VD_LOCATION, 0, 31, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, OTHER, ME, m, n, 13000) == M17L_RTEL_NOT_FOR_US);
    CHECK(m17l_rtel_rx(&r, GW, ME, 0, m, n, 13000) == M17L_RTEL_NOT_FOR_US);   /* own address unknown */
    n = vd(m, M17L_VD_LOCATION, M17L_VD_F_DST, 32, OTHER, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 13000) == M17L_RTEL_NOT_FOR_US);
    n = vd(m, M17L_VD_LOCATION, M17L_VD_F_DST, 33, ME, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, OTHER, ME, m, n, 13000) == M17L_RTEL_D1);
    n = vd(m, M17L_VD_LOCATION, M17L_VD_F_DST, 34, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 13000) == M17L_RTEL_MALFORMED);
    /* source identity: another station's report never replaces the peer's */
    m17l_rtel_snapshot(&r, ME, 13000, &s);
    int32_t lat = s.d1.lat_e7;
    {
        m17l_d1_t d = { M17L_D1_FIX_GNSS, 1, 2, 0, 0, 0, 0, M17L_D1_UNKNOWN };
        CHECK(m17l_d1_encode(&d, b) == 0);
    }
    n = vd(m, M17L_VD_LOCATION, 0, 35, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, OTHER, BCAST, ME, m, n, 13000) == M17L_RTEL_OTHER_SRC);
    m17l_rtel_snapshot(&r, ME, 13000, &s);
    CHECK(s.d1.lat_e7 == lat);

    /* versions and malformed bodies */
    d1_body(b, 2);
    b[0] |= 0x40;                                        /* version 1 */
    n = vd(m, M17L_VD_LOCATION, 0, 40, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 14000) == M17L_RTEL_BAD_VERSION);
    d1_body(b, 2);
    b[10] = (uint8_t)((b[10] & 0x80u) | 100u);           /* course code 100 (72-126 malformed) */
    n = vd(m, M17L_VD_LOCATION, 0, 41, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 14000) == M17L_RTEL_MALFORMED);
    d1_body(b, 2);
    n = vd(m, M17L_VD_LOCATION, 0, 42, 0, b, 12);
    m[n - 1] ^= 1;                                       /* CRC */
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 14000) == M17L_RTEL_MALFORMED);
    m[n - 1] ^= 1;
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n - 1, 14000) == M17L_RTEL_TRUNCATED);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, 6, 14000) == M17L_RTEL_TRUNCATED);
    m[2] |= 0x80;                                        /* unknown flag: a location stays on the legacy path */
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 14000) == M17L_RTEL_PASS);
    n = vd(m, M17L_DT1_VD_TYPE_PROPOSED, 0x80, 43, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 14000) == M17L_RTEL_MALFORMED);
    n = vd(m, M17L_DT1_VD_TYPE_PROPOSED, 0, 44, 0, b, 11);   /* DT1 must be 12 bytes */
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 14000) == M17L_RTEL_MALFORMED);
    /* random garbage never crashes and is never accepted from a non-peer */
    srand(5);
    for (int i = 0; i < 50000; i++) {
        uint8_t g[40];
        size_t gl = (size_t)(rand() % 40);
        for (size_t k = 0; k < gl; k++)
            g[k] = (uint8_t)rand();
        if (gl > 1 && rand() % 2) { g[0] = M17L_VD_MAGIC; g[1] = rand() % 2 ? 2 : 9; }
        m17l_rtel_res_t res = m17l_rtel_rx(&r, OTHER, BCAST, ME, g, gl, 15000);
        CHECK(res != M17L_RTEL_D1 && res != M17L_RTEL_DT1);
    }

    /* DT1: whose RSSI it is; unknown fields kept unknown */
    dt1_body(b, ME);
    n = vd(m, M17L_DT1_VD_TYPE_PROPOSED, 0, 50, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 16000) == M17L_RTEL_DT1);
    m17l_rtel_snapshot(&r, ME, 17000, &s);
    CHECK(s.have_dt1 && s.rssi_ours && s.dt1.rssi_dbm == -97 && s.dt1_rx_age_s == 1 && !s.dt1_stale);
    CHECK(s.dt1.charging == M17L_DT1_CHG_UNKNOWN && s.dt1.bat_pct == M17L_DT1_U8_UNKNOWN &&
          s.dt1.tx_power == M17L_DT1_PWR_UNKNOWN && s.dt1.uptime_s == M17L_DT1_UNKNOWN && s.dt1.bat_mv == 7400);
    dt1_body(b, OTHER);                                  /* the peer measured another station */
    n = vd(m, M17L_DT1_VD_TYPE_PROPOSED, 0, 51, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 18000) == M17L_RTEL_DT1);
    m17l_rtel_snapshot(&r, ME, 18000, &s);
    CHECK(!s.rssi_ours);
    m17l_rtel_snapshot(&r, ME, 18000u + 901000u, &s);
    CHECK(s.dt1_stale);
    b[0] |= 0x80;                                        /* DT1 version 2 */
    n = vd(m, M17L_DT1_VD_TYPE_PROPOSED, 0, 52, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, ME, ME, m, n, 19000) == M17L_RTEL_BAD_VERSION);

    /* clock rollover: received just before the wrap, read after it */
    m17l_rtel_init(&r);
    m17l_rtel_set_peer(&r, GW);
    d1_body(b, 1);
    n = vd(m, M17L_VD_LOCATION, 0, 60, 0, b, 12);
    CHECK(m17l_rtel_rx(&r, GW, BCAST, ME, m, n, 0xFFFFF000u) == M17L_RTEL_D1);
    m17l_rtel_snapshot(&r, ME, 0x00001F40u, &s);         /* 12.096 s later */
    CHECK(s.d1_rx_age_s == 12 && s.d1_fix_age_s == 13);
    /* a new peer forgets the old one's reports; the counters stay */
    uint32_t d1s = r.c.n[M17L_RTEL_D1];
    m17l_rtel_set_peer(&r, OTHER);
    m17l_rtel_snapshot(&r, ME, 0x00001F40u, &s);
    CHECK(!s.have_d1 && s.peer == OTHER && r.c.n[M17L_RTEL_D1] == d1s);
}

/* ---------------------------------------------------------------- dry run */
static void test_dry_run(void)
{
    m17l_rdry_t d;
    m17l_rdry_diag_t g;
    m17l_rcfg_t c;
    m17l_rcfg_defaults(&c);
    m17l_rdry_init(&d, 0);
    m17l_rdry_diag(&d, &g);
    CHECK(!g.sharing && g.tokens == 0 && g.next_pos_s == 36 && g.commits_pos == 0);   /* OFF, empty bucket */
    c.sharing = M17L_SHARE_DIRECTED;
    c.gateway = 0;                                       /* directed without a gateway: refused, no broadcast */
    CHECK(m17l_rdry_set_cfg(&d, &c) != 0);
    m17l_rdry_diag(&d, &g);
    CHECK(!g.sharing);
    c.gateway = GW;
    c.devtel = true;
    CHECK(m17l_rdry_set_cfg(&d, &c) == 0);
    m17l_rsrc_pos_t p = pos_fix(0);
    m17l_rsrc_dev_t dv = dev_none();
    dv.bat_pct = 80;
    m17l_rpol_in_t in;
    for (uint32_t s = 0; s < 2u * 3600u; s++) {
        uint32_t now = s * 1000u + 7u;
        p.fix_ms = now - 300u;
        p.speed_kmh = (uint16_t)(s % 600 < 300 ? 0 : 60);
        p.course_deg = (uint16_t)((s / 20u) % 2 ? 90 : 270);
        bool busy = s % 100 < 10;
        if (s >= 5000 && s < 5100)
            p.have = false;                              /* GPS lost for 100 s */
        else
            p.have = true;
        m17l_rsrc_rpol_in(&p, &dv, now, busy, &in);
        m17l_rdry_step(&d, &in);
        m17l_rdry_diag(&d, &g);
        if (s == 5) CHECK(g.pos_hold == M17L_HOLD_BUSY && g.why == 0);
        if (s == 20) CHECK(g.pos_hold == M17L_HOLD_BUDGET && g.next_pos_s == 16 && g.fix_valid);
        if (s == 36) CHECK(g.why == M17L_RWHY_FIRST && g.tokens == 1 && g.next_pos_s == 0);
        if (s == 5050) CHECK(g.pos_hold == M17L_HOLD_NO_FIX && !g.fix_valid && g.fix_age_s == M17L_RPOL_UNKNOWN);
        /* nothing is ever consumed: no commit, the rolling hours stay empty */
        CHECK(g.commits_pos == 0 && g.commits_tel == 0 && g.pos_in_hour == 0 && g.tel_in_hour == 0);
    }
    CHECK(g.tokens == 20 && g.recs_pos >= 1 && g.recs_tel >= 1 && g.checks == 7200 && g.last_why == M17L_RWHY_FIRST);
    /* low battery and critical battery are visible in the hold reason */
    dv.bat_pct = 5;
    m17l_rsrc_rpol_in(&p, &dv, 7200007u, false, &in);
    in.fix_ms = in.now_ms;
    m17l_rdry_step(&d, &in);
    m17l_rdry_diag(&d, &g);
    CHECK(g.pos_hold == M17L_HOLD_BATTERY && g.battery == M17L_BAT_CRITICAL);
}

/* ---------------------------------------------------------------- the apps service with M17L_RC23 */
static unsigned kv_n;
static bool kv_dry, kv_commit0, kv_peer;
static void kv(void *ctx, const char *k, const char *v)
{
    (void)ctx;
    kv_n++;
    if (strcmp(k, "rc23.mode") == 0 && strcmp(v, "dry_run") == 0) kv_dry = true;
    if (strcmp(k, "rc23.commits_pos") == 0 && strcmp(v, "0") == 0) kv_commit0 = true;
    if (strcmp(k, "rc23.peer_set") == 0 && strcmp(v, "1") == 0) kv_peer = true;
}

static struct {
    uint32_t now;
    unsigned sends;
    m17l_rsrc_pos_t pos;
    bool radio_free;
} R;

static uint32_t f_send(void *c, uint64_t dst, uint8_t t, const uint8_t *d, size_t n)
{
    (void)c; (void)dst; (void)t; (void)d; (void)n;
    R.sends++;
    return R.sends;
}
static uint64_t f_own(void *c) { (void)c; return ME; }
static uint32_t f_now(void *c) { (void)c; return R.now; }
static void f_inputs(void *c, m17l_rsrc_pos_t *pos, m17l_rsrc_dev_t *dev, bool *free_)
{
    (void)c;
    *pos = R.pos;
    dev->bat_pct = 70;
    *free_ = R.radio_free;
}

static void test_apps(void)
{
    static m17l_apps_t A;
    m17l_apps_ops_t o;
    memset(&o, 0, sizeof o);
    memset(&R, 0, sizeof R);
    o.send_packet = f_send;
    o.own = f_own;
    o.now_ms = f_now;
    o.rc23_inputs = f_inputs;
    R.now = 1000;
    R.radio_free = true;
    m17l_apps_init(&A, &o);
    const m17l_rdry_t *dr = m17l_apps_rc23_dry(&A);
    CHECK(m17l_rcfg_dst(&dr->pol.cfg) == 0 && m17l_apps_rc23_rx(&A)->peer == 0);   /* OFF, no peer after start */
    m17l_rcfg_t c;
    m17l_rcfg_defaults(&c);
    c.sharing = M17L_SHARE_DIRECTED;
    c.gateway = GW;
    c.devtel = true;
    c.loc_format = M17L_LOCFMT_D1;
    CHECK(m17l_apps_rc23_set_cfg(&A, &c) == 0 && m17l_apps_rc23_rx(&A)->peer == GW);
    /* an hour with a fix, a free radio and incoming reports: the dry run sends nothing */
    uint8_t m[64], b[12], v1[11] = { 0 };
    for (uint32_t s = 0; s < 3600; s++) {
        R.now = 1000u + s * 1000u;
        R.pos = pos_fix(R.now - 200u);
        if (s % 60 == 0) {
            d1_body(b, 1);
            size_t n = vd(m, M17L_VD_LOCATION, 0, (uint16_t)s, 0, b, 12);
            m17l_apps_rx_packet(&A, GW, BCAST, 0x00, m, n);
            dt1_body(b, ME);
            n = vd(m, M17L_DT1_VD_TYPE_PROPOSED, 0, (uint16_t)(s + 1), 0, b, 12);
            m17l_apps_rx_packet(&A, GW, ME, 0x00, m, n);
        }
        m17l_apps_poll(&A);
    }
    CHECK(R.sends == 0);
    CHECK(dr->checks >= 3599 && dr->checks <= 3601 && dr->pol.commits_pos == 0 && dr->pol.commits_tel == 0);
    CHECK(dr->recs_pos >= 1 && dr->last_why == M17L_RWHY_FIRST);
    const m17l_rtel_t *rx = m17l_apps_rc23_rx(&A);
    CHECK(rx->c.n[M17L_RTEL_D1] >= 1 && rx->c.n[M17L_RTEL_DT1] >= 1 && rx->have_d1 && rx->have_dt1);
    /* D1 / DT1 never reach the messenger; a v1 location still does, exactly as before */
    uint32_t vd0 = A.msgr.c.rx_vd;
    d1_body(b, 1);
    size_t n = vd(m, M17L_VD_LOCATION, 0, 9000, 0, b, 12);
    m17l_apps_rx_packet(&A, GW, BCAST, 0x00, m, n);
    m17l_apps_poll(&A);
    CHECK(A.msgr.c.rx_vd == vd0);
    n = vd(m, M17L_VD_LOCATION, 0, 9001, 0, v1, 11);
    m17l_apps_rx_packet(&A, GW, BCAST, 0x00, m, n);
    m17l_apps_poll(&A);
    CHECK(A.msgr.c.rx_vd == vd0 + 1 && rx->c.n[M17L_RTEL_PASS] == 1);
    /* the read-only view lists the dry run and the receiver */
    m17l_apps_rc23_view(&A, kv, NULL);
    CHECK(kv_n >= 30 && kv_dry && kv_commit0 && kv_peer && R.sends == 0);
}

int main(void)
{
    m17l_rcfg_callsign("N0CALL", &ME);
    m17l_rcfg_callsign("N0GATE", &GW);
    m17l_rcfg_callsign("N0OTHR", &OTHER);
    test_sources();
    test_receiver();
    test_dry_run();
    test_apps();
    printf("m17l_rc23: %d checks, %d failed; rtel %u, rdry %u, apps rc23 state %u bytes\n", checks, fails,
           (unsigned)sizeof(m17l_rtel_t), (unsigned)sizeof(m17l_rdry_t),
           (unsigned)(sizeof(m17l_rtel_t) + sizeof(m17l_rdry_t) + sizeof(m17l_rsrc_up_t) + 12u));
    return fails != 0;
}
