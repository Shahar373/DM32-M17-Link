/* SPDX-License-Identifier: MIT */
/* Host test: received HD DATA objects in the messenger (m17l_apps_rx_hd, M17L_HD, FP3 laboratory). SIMULATION: a fake
 * radio that counts every send. Checked: text, position and telemetry land where a standard M17 packet's would, say that
 * they came by HD, never cause a transmission or a receipt, and everything else is refused whole. */
#include "m17l_apps.h"
#include "m17l_d1.h"
#include "m17l_dt1.h"
#include "m17l_rtel.h"
#include "m17l_vd.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int fails, checks, sends;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define ME 0x000000123456ull
#define PEER 0x0000000A0A0Aull
#define OTHER 0x0000000B0B0Bull

static uint32_t now = 500000;
static uint64_t own = ME;
static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n) { (void)c; (void)dst; (void)type; (void)d; (void)n; sends++; return 0; }
static bool f_result(void *c, uint32_t *t, bool *s) { (void)c; (void)t; (void)s; return false; }
static uint64_t f_own(void *c) { (void)c; return own; }
static uint32_t f_now(void *c) { (void)c; return now; }
static int16_t f_rssi(void *c) { (void)c; return -70; }

static m17l_apps_t A;

static size_t obj(uint8_t *o, uint8_t kind, uint32_t id, const void *body, size_t n)
{
    memset(o, 0, 10);
    o[0] = 0xD1; o[1] = kind;
    for (int i = 0; i < 4; i++) o[2 + i] = (uint8_t)(id >> (24 - 8 * i));
    memcpy(o + 10, body, n);
    return 10 + n;
}

static void polls(void) { for (int i = 0; i < 400; i++) { now += 100; m17l_apps_poll(&A); } }

int main(void)
{
    m17l_apps_ops_t o;
    uint8_t b[400];
    size_t n;

    memset(&o, 0, sizeof o);
    o.send_packet = f_send; o.packet_result = f_result; o.own = f_own; o.now_ms = f_now; o.rssi = f_rssi;
    m17l_apps_init(&A, &o);
    polls();
    int before = sends;

    static const char HE[] = "\xd7\xa9\xd7\x9c\xd7\x95\xd7\x9d 18:30";
    n = obj(b, 1, 1, HE, sizeof HE - 1);
    CHECK(m17l_apps_rx_hd(&A, PEER, b, n));
    CHECK(A.msgr.n_inbox == 1 && !strcmp(A.msgr.inbox[0].text, HE) && A.msgr.inbox[0].peer == PEER);
    CHECK((A.msgr.inbox[0].tok & (M17L_RXM_RF | M17L_RXM_HD)) == (M17L_RXM_RF | M17L_RXM_HD));
    CHECK(!(A.msgr.inbox[0].tok & M17L_RXM_RSSI));           /* no level is claimed */

    char longest[M17L_MSGR_TEXT + 1];
    memset(longest, 'x', sizeof longest);
    n = obj(b, 1, 2, longest, M17L_MSGR_TEXT);
    CHECK(m17l_apps_rx_hd(&A, PEER, b, n) && strlen(A.msgr.inbox[0].text) == M17L_MSGR_TEXT);
    n = obj(b, 1, 3, longest, M17L_MSGR_TEXT + 1);
    CHECK(!m17l_apps_rx_hd(&A, PEER, b, n) && A.msgr.n_inbox == 2);       /* refused whole, never cut */

    static const uint8_t bad8[] = {'a', 0xC3}, zero[] = {'a', 0, 'b'};
    n = obj(b, 1, 4, bad8, sizeof bad8); CHECK(!m17l_apps_rx_hd(&A, PEER, b, n));
    n = obj(b, 1, 5, zero, sizeof zero); CHECK(!m17l_apps_rx_hd(&A, PEER, b, n));
    CHECK(!m17l_apps_rx_hd(&A, PEER, b, 10));                /* an envelope with nothing in it */
    CHECK(!m17l_apps_rx_hd(&A, PEER, b, 0));
    for (unsigned kind = 0; kind < 256; kind++)
        if (kind < 1 || kind > 3) { n = obj(b, (uint8_t)kind, 6, "abcdefghijkl", 11); CHECK(!m17l_apps_rx_hd(&A, PEER, b, n)); }
    n = obj(b, 1, 7, "abc", 3); b[0] = 0xD2; CHECK(!m17l_apps_rx_hd(&A, PEER, b, n));
    CHECK(A.msgr.n_inbox == 2);

    /* a position: the station's page, no message */
    m17l_vd_msg_t m;
    m17l_vd_location_t l = {320853000, 347818000, 0, 0};
    memset(&m, 0, sizeof m);
    CHECK(m17l_vd_set_location(&m, &l));
    n = obj(b, 2, 0x00010020u, m.body, m.len);
    CHECK(m17l_apps_rx_hd(&A, PEER, b, n));
    int seen = 0;
    for (unsigned i = 0; i < M17L_MSGR_STATIONS; i++)
        if (A.msgr.stations[i].addr == PEER && A.msgr.stations[i].has_loc) seen += A.msgr.stations[i].loc.lat_e7 == 320853000;
    CHECK(seen == 1 && A.msgr.n_inbox == 2);
    CHECK(!m17l_apps_rx_hd(&A, PEER, b, n - 1) && !m17l_apps_rx_hd(&A, PEER, b, n + 2));       /* n + 1 is a D1's length */

    /* the position a radio itself sends (D1, 12 bytes), from any station: kept as a v1 position is; without a fix it is refused */
    m17l_d1_t d1;
    uint8_t db[M17L_D1_LEN];
    memset(&d1, 0, sizeof d1);
    d1.fix = M17L_D1_FIX_3D;
    d1.lat_e7 = 327940000;
    d1.lon_e7 = 349890000;
    d1.alt_m = M17L_D1_ALT_UNKNOWN;
    d1.age_s = d1.acc_cm = d1.speed_cmps = d1.course_cdeg = M17L_D1_UNKNOWN;
    CHECK(m17l_d1_encode(&d1, db) == M17L_D1_OK);
    n = obj(b, 2, 0x00010021u, db, sizeof db);
    CHECK(m17l_apps_rx_hd(&A, OTHER, b, n));
    seen = 0;
    for (unsigned i = 0; i < M17L_MSGR_STATIONS; i++)
        if (A.msgr.stations[i].addr == OTHER && A.msgr.stations[i].has_loc) seen += A.msgr.stations[i].loc.lat_e7 / 1000 == 327940;
    CHECK(seen == 1);

    /* telemetry: kept of the chosen Gateway only, as for a packet. From anybody else it is refused, and counted so */
    m17l_dt1_t t;
    uint8_t dt[M17L_DT1_LEN];
    memset(&t, 0, sizeof t);
    t.role = M17L_DT1_ROLE_GATEWAY;
    t.bat_mv = 7400;
    t.bat_pct = t.sats = M17L_DT1_U8_UNKNOWN;
    t.charging = M17L_DT1_CHG_UNKNOWN;
    t.gps = M17L_DT1_GPS_UNKNOWN;
    t.rssi_kind = M17L_DT1_RSSI_NONE;
    t.rssi_dbm = M17L_DT1_RSSI_UNKNOWN;
    t.rssi_age_s = t.uptime_s = M17L_DT1_UNKNOWN;
    t.tx_power = M17L_DT1_PWR_UNKNOWN;
    CHECK(m17l_dt1_encode(&t, dt) == M17L_DT1_OK);
    n = obj(b, 3, 9, dt, sizeof dt);
    CHECK(!m17l_apps_rx_hd(&A, PEER, b, n) && !A.rc23.rx.have_dt1);
    m17l_rtel_set_peer(&A.rc23.rx, PEER);
    CHECK(!m17l_apps_rx_hd(&A, OTHER, b, n) && !A.rc23.rx.have_dt1);
    CHECK(m17l_apps_rx_hd(&A, PEER, b, n) && A.rc23.rx.have_dt1);
    CHECK(A.rc23.rx.dt1.bat_mv == 7400);
    b[10] |= 0xC0;                                          /* a version nobody knows */
    CHECK(!m17l_apps_rx_hd(&A, PEER, b, n));

    own = 0;                                                 /* a radio without an address */
    n = obj(b, 1, 10, "abc", 3);
    CHECK(!m17l_apps_rx_hd(&A, PEER, b, n) && A.msgr.n_inbox == 2);
    own = ME;

    srand(1);
    for (int i = 0; i < 200000; i++) {
        size_t k = (size_t)(rand() % 200);
        for (size_t j = 0; j < k; j++) b[j] = (uint8_t)rand();
        if (k > 1 && (i & 1)) { b[0] = 0xD1; b[1] = (uint8_t)(1 + rand() % 3); }
        (void)m17l_apps_rx_hd(&A, PEER, b, k);
    }
    polls();
    CHECK(sends == before);                                  /* nothing was ever given to the transmitter */
    printf("HD objects in the messenger: %d checks, %d failures\n", checks, fails);
    return fails != 0;
}
