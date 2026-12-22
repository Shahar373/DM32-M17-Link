/* SPDX-License-Identifier: MIT */
/* RC2.3 Phase C2 (docs/rc2-3/PHASE_C2.md): the transmit stage (m17l_rtx) inside the real apps service, on a SIMULATED
 * radio: the packet slot, its SENT / failed verdict, a channel that is busy, GPS fixes and battery values are all
 * synthetic. Nothing here touches a radio, a serial port or RF.
 *
 *   test_m17l_rtx                          unit scenarios, then a 6-hour endurance run with its own checks
 *   test_m17l_rtx --endurance FILE HOURS   the endurance run only; every report the simulated radio "sends" is written
 *                                          to FILE as one JSON line with the inputs it was built from (the Python
 *                                          reference of PR #66 re-encodes them: tools/rc23/verify_c2_packets.py)
 *
 * Built with the switches of the m17link-rc23-c2 profile (M17L_RC23_TX, reliable messaging, DATA ONLY, POSREP). The
 * harness keeps its own account of what went on air and checks it against the policy's. The harness may use floating
 * point (the movement model); the firmware modules under test do not. */
#include "m17l_apps.h"
#include "m17l_d1.h"
#include "m17l_dt1.h"
#include "m17l_rtx.h"
#include "m17l_vd.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if !M17L_RC23_TX
#error "build with -DM17L_RC23_TX=1"
#endif

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

#define BCAST 0xFFFFFFFFFFFFull
#define PI_D 3.14159265358979323846     /* M_PI is not standard C (MSVC lacks it) */
static uint64_t ME, GW, GW2;

/* ---------------------------------------------------------------- the simulated radio */
#define HOUR_MS 3600000u
#define LOG_MAX 8192u
static struct {
    uint32_t t;                 /* simulated time since the harness started, ms */
    uint32_t boot;              /* t of the last power-up: the radio's clock (hal_millis) starts at 0 then */
    bool busy;                  /* a call is received or sent, the operator holds PTT: the radio is not free */
    bool able;                  /* an M17 channel, TX allowed */
    bool refuse;                /* the slot refuses the next requests */
    unsigned fail_pct;          /* the share of packets that are not sent (no clear slot before the CSMA deadline) */
    uint32_t seed;
    /* the slot */
    uint32_t tok, next_tok, done_at;
    uint64_t dst;
    uint8_t type, buf[128];
    size_t n;
    bool rc23;
    char inputs[400];
    /* inputs */
    m17l_rsrc_pos_t pos;
    m17l_rsrc_dev_t dev;
    /* the operator's side, as the harness knows it */
    bool shared;                /* sharing confirmed since the last power-up */
    /* what went on air */
    FILE *log;
    uint32_t pos_on_air[LOG_MAX], tel_on_air[LOG_MAX];
    unsigned n_pos, n_tel, n_texts, n_legacy, max_pos_hour, max_tel_hour;
    unsigned tx_disabled, tx_busy, dup_ids, bad_frames, f_dst;
    uint16_t last_ids[64];
    unsigned n_ids;
    unsigned texts_submitted;
    uint8_t pos_pkt[32], tel_pkt[32];   /* the last position / DT1 on air */
    uint64_t pos_dst, tel_dst;
} R;

static m17l_apps_t A;
static m17l_apps_ops_t O;

static uint32_t rnd(void) { R.seed = R.seed * 1103515245u + 12345u; return (R.seed >> 8) & 0xFFFFFFu; }
static uint32_t now_ms(void) { return R.t - R.boot; }

static bool is_rc23(uint8_t type, const uint8_t *d, size_t n)
{
    if (type != 0x00 || n < 8 || d[0] != M17L_VD_MAGIC)
        return false;
    return (d[1] == M17L_VD_LOCATION && (d[5] == 12u || d[5] == 11u)) || d[1] == M17L_DT1_VD_TYPE_PROPOSED;
}

static uint32_t f_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
    (void)c;
    if (R.refuse || R.tok != 0u || n > sizeof R.buf)
        return 0;
    R.rc23 = is_rc23(type, d, n);
    if (R.rc23 && (R.busy || !R.able))
        R.tx_busy++;                     /* the stage asked while the radio was not free: must stay 0 */
    R.tok = ++R.next_tok;
    R.done_at = R.t + 180u + rnd() % 400u;   /* CSMA wait and about 160 ms of air */
    R.dst = dst;
    R.type = type;
    memcpy(R.buf, d, n);
    R.n = n;
    const m17l_rsrc_pos_t *p = &R.pos;
    const m17l_rsrc_dev_t *v = &R.dev;
    snprintf(R.inputs, sizeof R.inputs,
             "{\"now_ms\":%lu,\"have\":%d,\"receiver\":%d,\"lat_e7\":%ld,\"lon_e7\":%ld,\"alt_m\":%ld,\"speed_kmh\":%u,"
             "\"course_deg\":%u,\"fix_ms\":%lu,\"gps_on\":%d,\"sats\":%u,\"gsa\":%u,\"bat_mv\":%u,\"bat_pct\":%u,"
             "\"power_idx\":%u,\"power_count\":%u,\"peer\":%llu,\"lq_have\":%d,\"rssi\":%d,\"heard_ms\":%lu,"
             "\"uptime_s\":%lu,\"hdop10\":%u}",
             (unsigned long)now_ms(), p->have, p->receiver, (long)p->lat_e7, (long)p->lon_e7, (long)p->alt_m,
             p->speed_kmh, p->course_deg, (unsigned long)p->fix_ms, p->gps_on, p->sats, p->gsa_mode, v->bat_mv,
             v->bat_pct, v->power_idx, v->power_count, (unsigned long long)A.rc23.rx.peer, v->lq_have, v->rssi_last,
             (unsigned long)v->heard_ms, (unsigned long)A.rc23.uptime_s,
             p->hdop10);
    return R.tok;
}

static unsigned in_hour(const uint32_t *t, unsigned n, uint32_t now)
{
    unsigned k = 0;
    for (unsigned i = n; i-- > 0 && now - t[i] < HOUR_MS;)
        k++;
    return k;
}

static void on_air(void)
{
    const uint8_t *d = R.buf;
    if (R.type == 0x00 && R.n > 6 && d[0] == M17L_VD_MAGIC && d[1] == M17L_VD_TEXT)
        R.n_texts++;
    if (!R.rc23)
        return;
    if (!R.shared)
        R.tx_disabled++;                 /* sent while the operator had not confirmed sharing: must stay 0 */
    if (d[2] & M17L_VD_F_DST)
        R.f_dst++;
    uint16_t c = m17l_vd_crc(d, R.n - 2u);
    if (R.n != 6u + d[5] + 2u || d[R.n - 2] != (uint8_t)(c >> 8) || d[R.n - 1] != (uint8_t)c)
        R.bad_frames++;
    uint16_t id = (uint16_t)(d[3] << 8 | d[4]);
    for (unsigned i = 0; i < R.n_ids && i < 64u; i++)
        if (R.last_ids[i] == id)
            R.dup_ids++;                 /* the same report twice (ids repeat only after 65536 packets) */
    R.last_ids[R.n_ids++ % 64u] = id;
    bool tel = d[1] == M17L_DT1_VD_TYPE_PROPOSED;
    memcpy(tel ? R.tel_pkt : R.pos_pkt, d, R.n < 32u ? R.n : 32u);
    *(tel ? &R.tel_dst : &R.pos_dst) = R.dst;
    if (tel) {
        if (R.n_tel < LOG_MAX)
            R.tel_on_air[R.n_tel++] = R.t;
        unsigned h = in_hour(R.tel_on_air, R.n_tel, R.t);
        if (h > R.max_tel_hour)
            R.max_tel_hour = h;
    } else {
        if (R.n_pos < LOG_MAX)
            R.pos_on_air[R.n_pos++] = R.t;
        unsigned h = in_hour(R.pos_on_air, R.n_pos, R.t);
        if (h > R.max_pos_hour)
            R.max_pos_hour = h;
    }
    if (R.log != NULL) {
        fprintf(R.log, "{\"t_ms\":%lu,\"dst\":%llu,\"m17_type\":%u,\"hex\":\"", (unsigned long)R.t,
                (unsigned long long)R.dst, R.type);
        for (size_t i = 0; i < R.n; i++)
            fprintf(R.log, "%02x", d[i]);
        fprintf(R.log, "\",\"fmt_cfg\":%u,\"in\":%s}\n", A.rc23.dry.pol.cfg.loc_format, R.inputs);
    }
}

static bool f_result(void *c, uint32_t *tok, bool *sent)
{
    (void)c;
    if (R.tok == 0u || (int32_t)(R.t - R.done_at) < 0)
        return false;
    *tok = R.tok;
    *sent = rnd() % 100u >= R.fail_pct;
    if (*sent)
        on_air();
    R.tok = 0;
    return true;
}

static uint64_t f_own(void *c) { (void)c; return ME; }
static uint32_t f_now(void *c) { (void)c; return now_ms(); }
static bool f_free(void *c) { (void)c; return !R.busy && R.able && R.tok == 0u; }
static bool f_able(void *c) { (void)c; return R.able; }
static void f_inputs(void *c, m17l_rsrc_pos_t *pos, m17l_rsrc_dev_t *dev, bool *free_)
{
    (void)c;
    *pos = R.pos;
    R.dev.peer = A.rc23.rx.peer;
    *dev = R.dev;
    *free_ = f_free(NULL);
}
static bool f_fix(void *c, m17l_posrep_fix_t *f)
{
    (void)c;
    if (!R.pos.have)
        return false;
    memset(f, 0, sizeof *f);
    f->lat_e7 = R.pos.lat_e7;
    f->lon_e7 = R.pos.lon_e7;
    f->fix_ms = R.pos.fix_ms;
    f->valid = true;
    f->from_receiver = R.pos.receiver;
    f->acc_m = M17L_POSREP_ACC_UNKNOWN;
    return true;
}

static void boot(void)
{
    R.boot = R.t;
    R.tok = 0;                           /* the radio restarts too: its slot is empty */
    R.shared = false;
    memset(&O, 0, sizeof O);
    O.send_packet = f_send;
    O.packet_result = f_result;
    O.own = f_own;
    O.now_ms = f_now;
    O.rc23_inputs = f_inputs;
    O.rc23_tx_able = f_able;
    O.posrep_tx_ok = f_free;
    O.posrep_fix = f_fix;
    m17l_apps_init(&A, &O);
}

static void set_fix(double lat, double lon, uint16_t kmh, uint16_t course)
{
    R.pos.have = R.pos.receiver = R.pos.gps_on = true;
    R.pos.lat_e7 = (int32_t)lrint(lat * 1e7);
    R.pos.lon_e7 = (int32_t)lrint(lon * 1e7);
    R.pos.alt_m = 35;
    R.pos.speed_kmh = kmh;
    R.pos.course_deg = course;
    R.pos.fix_ms = now_ms();
    R.pos.sats = 9;
    R.pos.gsa_mode = 3;
    R.pos.hdop10 = 11;
}

/* The operator's confirmation on the radio: the configuration, then the arming of exactly that destination */
static bool share(uint8_t mode, uint64_t gw, uint8_t fmt, bool devtel)
{
    m17l_rcfg_t c = A.rc23.dry.pol.cfg;
    c.sharing = mode;
    c.gateway = gw;
    c.loc_format = fmt;
    c.devtel = devtel;
    if (m17l_apps_rc23_set_cfg(&A, &c) != 0)
        return false;
    m17l_apps_rc23_arm(&A, mode != M17L_SHARE_OFF);
    R.shared = mode != M17L_SHARE_OFF;
    return true;
}

static void stop_sharing(void)
{
    m17l_apps_rc23_arm(&A, false);
    R.shared = false;
}

/* Advance ms of simulated time in 50 ms UI ticks; the fix follows the clock while follow is set */
static void run(uint32_t ms, bool follow)
{
    for (uint32_t k = 0; k < ms; k += 50u) {
        R.t += 50u;
        if (follow && R.pos.have && (now_ms() % 1000u) < 50u)
            R.pos.fix_ms = now_ms();
        m17l_apps_poll(&A);
    }
}

static const m17l_rtx_t *TX(void) { return m17l_apps_rc23_tx(&A); }

static void reset_harness(uint32_t seed)
{
    FILE *log = R.log;
    memset(&R, 0, sizeof R);
    R.log = log;
    R.seed = seed;
    R.able = true;
    R.t = 1000u;
    R.dev.bat_mv = 7600;
    R.dev.bat_pct = 70;
    R.dev.power_idx = 3;
    R.dev.power_count = 5;
    R.dev.rssi_last = M17L_RSRC_RSSI_NONE;
    boot();
}

/* ---------------------------------------------------------------- unit scenarios */
static void test_off_and_opt_in(void)
{
    reset_harness(1);
    set_fix(32.0853, 34.7818, 0, 0xFFFFu);
    run(600000u, true);                              /* 10 min with a fix, sharing Off after start */
    CHECK(R.next_tok == 0 && TX()->state == M17L_RTX_OFF);
    /* configured but not confirmed: nothing */
    m17l_rcfg_t c = A.rc23.dry.pol.cfg;
    c.sharing = M17L_SHARE_DIRECTED;
    c.gateway = GW;
    CHECK(m17l_apps_rc23_set_cfg(&A, &c) == 0);
    run(300000u, true);
    CHECK(R.next_tok == 0 && TX()->state == M17L_RTX_CONFIRM && TX()->c.not_armed >= 1);
    CHECK(A.rc23.dry.pol.commits_pos == 0);
    /* confirmed: the first report after one refill of the bucket (it starts empty) */
    m17l_apps_rc23_arm(&A, true);
    R.shared = true;
    run(10000u, true);                               /* the bucket refilled while sharing was Off */
    CHECK(R.n_pos == 1 && R.dst == GW && R.type == 0x00 && R.buf[1] == M17L_VD_LOCATION && R.buf[5] == 11u);
    CHECK((R.buf[2] & M17L_VD_F_DST) == 0 && A.rc23.dry.pol.commits_pos == 1 && TX()->c.sent[M17L_RPOL_POS] == 1);
    CHECK(TX()->have_ok[M17L_RPOL_POS] && TX()->ok_dst[M17L_RPOL_POS] == GW && TX()->ok_fmt == M17L_LOCFMT_V1);
    /* v1 is byte for byte what the legacy report sends: the same body builder and the messenger's id counter */
    m17l_vd_msg_t m;
    CHECK(m17l_vd_decode(R.buf, R.n, &m) > 0 && m.type == M17L_VD_LOCATION && m.len == 11u);
    m17l_vd_location_t l;
    CHECK(m17l_vd_get_location(&m, &l) && l.lat_e7 == 320853000 && l.lon_e7 == 347818000);
    CHECK(m.id + 1u == A.msgr.next_wire);
    /* the operator stops sharing: Off, disarmed, nothing more */
    unsigned n = R.n_pos;
    stop_sharing();
    run(900000u, true);
    CHECK(R.n_pos == n && TX()->state == M17L_RTX_OFF && m17l_rcfg_dst(&A.rc23.dry.pol.cfg) == 0);
}

static void test_d1_broadcast_and_dt1(void)
{
    reset_harness(2);
    set_fix(32.0853, 34.7818, 50, 270);
    R.dev.lq_have = true;
    R.dev.rssi_last = -97;
    CHECK(share(M17L_SHARE_DIRECTED, GW, M17L_LOCFMT_D1, true));
    run(40000u, true);
    R.dev.heard_ms = now_ms() - 42000u;
    CHECK(R.n_pos == 1 && R.buf[5] == M17L_D1_LEN && R.dst == GW);
    m17l_d1_rx_t d;
    CHECK(m17l_d1_decode(R.buf + 6, M17L_D1_LEN, &d) == M17L_D1_OK && d.fix == M17L_D1_FIX_3D);
    CHECK(d.lat_e7 > 320852900 && d.lat_e7 < 320853100 && d.speed_cmps != M17L_D1_UNKNOWN);
    /* the first DT1 one interval (300 s) after the start: the rolling hour is lost with the RAM (Phase B) */
    run(240000u, true);
    CHECK(R.n_tel == 0);
    run(30000u, true);
    CHECK(R.n_tel == 1 && R.tel_pkt[1] == M17L_DT1_VD_TYPE_PROPOSED && R.tel_dst == GW && R.tel_pkt[5] == 12u);
    m17l_dt1_t t;
    CHECK(m17l_dt1_decode(R.tel_pkt + 6, M17L_DT1_LEN, &t) == M17L_DT1_OK && t.role == M17L_DT1_ROLE_HANDHELD);
    CHECK(t.charging == M17L_DT1_CHG_UNKNOWN && t.bat_pct == 70 && t.tx_power == M17L_DT1_PWR_HIGH && t.sats == 9);
    CHECK(t.rssi_kind == M17L_DT1_RSSI_LAST && t.rssi_dbm == -97 && t.rssi_tag == m17l_dt1_tag(GW));
    CHECK((t.caps & (M17L_DT1_CAP_LOC_D1 | M17L_DT1_CAP_DT1 | M17L_DT1_CAP_ACK)) ==
          (M17L_DT1_CAP_LOC_D1 | M17L_DT1_CAP_DT1 | M17L_DT1_CAP_ACK));
    /* DT1 at most every 300 s by default: 12 in an hour at most */
    run(3600000u, true);
    CHECK(R.max_tel_hour <= 12 && R.max_tel_hour >= 11);
    /* broadcast with D1 configured: positions go as v1 (legacy radios decode them), to everyone */
    CHECK(share(M17L_SHARE_BROADCAST, GW, M17L_LOCFMT_D1, false));
    unsigned n = R.n_pos;
    run(400000u, true);
    CHECK(R.n_pos > n && R.pos_dst == BCAST && R.pos_pkt[1] == M17L_VD_LOCATION && R.pos_pkt[5] == 11u);
    CHECK(TX()->ok_fmt == M17L_LOCFMT_V1);
}

static void test_accounting(void)
{
    reset_harness(3);
    set_fix(32.0853, 34.7818, 0, 0xFFFFu);
    CHECK(share(M17L_SHARE_DIRECTED, GW, M17L_LOCFMT_V1, false));
    CHECK(TX()->try_res == M17L_RTX_TRY_NONE);     /* FP2.1 diagnostics: nothing tried yet */
    /* every packet fails on air (no clear slot): nothing is used, the policy tries again */
    R.fail_pct = 100;
    run(120000u, true);
    CHECK(R.n_pos == 0 && TX()->c.failed[M17L_RPOL_POS] >= 1 && A.rc23.dry.pol.commits_pos == 0);
    CHECK(m17l_rpol_pos_in_hour(&A.rc23.dry.pol) == 0);
    CHECK(TX()->try_res == M17L_RTX_TRY_NOT_SENT || TX()->try_res == M17L_RTX_TRY_WAITING);
    CHECK(TX()->try_kind == M17L_RPOL_POS);
    /* the slot refuses: nothing used either */
    R.fail_pct = 0;
    R.refuse = true;
    run(60000u, true);
    CHECK(R.n_pos == 0 && TX()->c.refused[M17L_RPOL_POS] >= 1 && A.rc23.dry.pol.commits_pos == 0);
    CHECK(TX()->try_res == M17L_RTX_TRY_NOT_SENT); /* refused by the slot: never shown as sent */
    R.refuse = false;
    run(5000u, true);
    CHECK(R.n_pos == 1 && A.rc23.dry.pol.commits_pos == 1 && TX()->c.acct_errors == 0);
    CHECK(TX()->try_res == M17L_RTX_TRY_SENT && TX()->try_fmt == M17L_LOCFMT_V1);
    /* a configuration change while the report is in the slot: the slot cannot be recalled, so a SENT report is
       still charged (the rolling hour counts it), and nothing is lost from the books */
    m17l_rcfg_t c = A.rc23.dry.pol.cfg;
    c.mode = M17L_RMODE_FIXED;
    c.fixed_s = 10;
    CHECK(m17l_apps_rc23_set_cfg(&A, &c) == 0);
    m17l_apps_rc23_arm(&A, true);
    unsigned before = A.rc23.dry.pol.commits_pos;
    for (int i = 0; i < 400 && R.tok == 0u; i++)
        run(50u, true);
    CHECK(R.tok != 0u);
    c.loc_format = M17L_LOCFMT_D1;           /* a new format: the recommendation is forgotten */
    CHECK(m17l_apps_rc23_set_cfg(&A, &c) == 0);
    run(2000u, true);
    CHECK(TX()->c.sent_after_change == 1 && A.rc23.dry.pol.commits_pos >= before + 1 && TX()->c.acct_errors == 0);
    CHECK(A.rc23.dry.pol.commits_pos == TX()->c.sent[M17L_RPOL_POS] && R.n_pos == TX()->c.sent[M17L_RPOL_POS]);
}

static void test_busy_gps_and_superseded(void)
{
    reset_harness(4);
    set_fix(32.0, 34.0, 60, 90);
    CHECK(share(M17L_SHARE_DIRECTED, GW, M17L_LOCFMT_D1, false));
    /* a call: the radio is busy for two minutes; the report waits and is never sent late */
    R.busy = true;
    for (int s = 0; s < 120; s++) {
        R.pos.lon_e7 += 1667;            /* about 60 km/h east */
        run(1000u, true);
    }
    CHECK(R.n_pos == 0 && TX()->c.deferred_busy > 60 && TX()->state == M17L_RTX_DEFER_BUSY && R.tx_busy == 0);
    int32_t lon_now = R.pos.lon_e7;
    R.busy = false;
    run(1500u, true);                    /* the channel must be free on two checks in a row */
    run(1500u, true);
    CHECK(R.n_pos == 1);
    m17l_d1_rx_t d;
    CHECK(m17l_d1_decode(R.pos_pkt + 6, M17L_D1_LEN, &d) == M17L_D1_OK);
    CHECK(d.lon_e7 >= lon_now - 70 && d.lon_e7 <= lon_now + 70 && d.age_s <= 1u);   /* the fix of that moment */
    /* GPS lost: nothing; stale: nothing; recovery: a report */
    unsigned n = R.n_pos;
    R.pos.have = false;
    run(120000u, false);
    CHECK(R.n_pos == n && TX()->state == M17L_RTX_WAIT_GPS);
    R.pos.have = true;
    R.pos.fix_ms = now_ms() - 30000u;    /* an old fix: stale */
    run(60000u, false);
    CHECK(R.n_pos == n && TX()->state == M17L_RTX_WAIT_GPS);
    R.pos.fix_ms = now_ms();
    run(15000u, true);
    CHECK(R.n_pos == n + 1);
    /* a typed-in position is never reported */
    R.pos.receiver = false;
    run(600000u, true);
    CHECK(R.n_pos == n + 1 && TX()->state == M17L_RTX_WAIT_GPS);
    R.pos.receiver = true;
    /* reports unavailable (TX inhibit, receive-only channel): nothing, said so */
    R.able = false;
    run(600000u, true);
    CHECK(R.n_pos == n + 1 && TX()->state == M17L_RTX_UNAVAILABLE && R.tx_busy == 0);
}

static void test_peer_change_and_reboot(void)
{
    reset_harness(5);
    set_fix(32.0, 34.0, 0, 0xFFFFu);
    CHECK(share(M17L_SHARE_DIRECTED, GW, M17L_LOCFMT_V1, false));
    run(60000u, true);
    CHECK(R.n_pos == 1);
    /* another Gateway: disarmed until the operator confirms it */
    m17l_rcfg_t c = A.rc23.dry.pol.cfg;
    c.gateway = GW2;
    CHECK(m17l_apps_rc23_set_cfg(&A, &c) == 0);
    CHECK(TX()->armed_dst == 0 && A.rc23.rx.peer == GW2);
    R.shared = false;
    run(900000u, true);
    CHECK(R.n_pos == 1 && TX()->state == M17L_RTX_CONFIRM);
    /* broadcast was never chosen: no fallback to it */
    for (unsigned i = 0; i < R.n_ids; i++)
        CHECK(R.dst != BCAST);
    CHECK(share(M17L_SHARE_DIRECTED, GW2, M17L_LOCFMT_V1, false));
    run(400000u, true);
    CHECK(R.n_pos >= 2 && R.dst == GW2);
    /* a reboot: Off, disarmed, no peer, budgets empty */
    boot();
    CHECK(m17l_rcfg_dst(&A.rc23.dry.pol.cfg) == 0 && TX()->armed_dst == 0 && A.rc23.rx.peer == 0);
    unsigned n = R.n_pos;
    run(1800000u, true);
    CHECK(R.n_pos == n && R.next_tok >= 2 && TX()->state == M17L_RTX_OFF);
}

static void test_budget(void)
{
    reset_harness(6);
    set_fix(32.0, 34.0, 0, 0xFFFFu);
    CHECK(share(M17L_SHARE_DIRECTED, GW, M17L_LOCFMT_V1, false));
    m17l_rcfg_t c = A.rc23.dry.pol.cfg;
    c.mode = M17L_RMODE_FIXED;
    c.fixed_s = 10;                      /* 360 per hour asked: the budget must hold it to 100-120 */
    CHECK(m17l_apps_rc23_set_cfg(&A, &c) == 0);
    m17l_apps_rc23_arm(&A, true);
    run(3u * HOUR_MS, true);
    CHECK(R.max_pos_hour <= 120 && R.max_pos_hour >= 100 && TX()->c.deferred_budget > 0);
    CHECK(A.rc23.dry.pol.commits_pos == R.n_pos && TX()->c.acct_errors == 0);
    /* recovery: back to the 60-second walking pace, the bucket refills */
    c.mode = M17L_RMODE_ADAPTIVE;
    CHECK(m17l_apps_rc23_set_cfg(&A, &c) == 0);
    m17l_apps_rc23_arm(&A, true);
    run(HOUR_MS, true);
    CHECK(m17l_rpol_tokens(&A.rc23.dry.pol) >= 10);
}

static void test_legacy_and_messages(void)
{
    reset_harness(7);
    set_fix(32.0, 34.0, 0, 0xFFFFu);
    /* the older automatic report does not exist beside RC2.3 sharing (FP2, F-03): switched on, it sends nothing and
     * goes off by itself, before RC2.3 sharing is chosen and after */
    A.msgr.set.share_location = true;
    m17l_apps_posrep_set(&A, 3, 0);      /* every 60 s */
    run(200000u, true);
    CHECK(A.pr.r.sent == 0 && R.next_tok == 0 && !A.msgr.set.share_location && A.pr.every == 0);
    CHECK(share(M17L_SHARE_BROADCAST, 0, M17L_LOCFMT_V1, false));
    unsigned n0 = R.n_pos, s0 = TX()->c.sent[M17L_RPOL_POS];
    run(1200000u, true);
    /* one automatic path at a time: every position on air now is one of the transmit stage's */
    CHECK(R.n_pos - n0 >= 2 && R.n_pos - n0 == TX()->c.sent[M17L_RPOL_POS] - s0 && A.pr.r.sent == 0);
    /* the operator's messages go out while reports run (reliable messaging defers a busy slot, never drops) */
    for (int i = 0; i < 20; i++) {
        char t[16];
        snprintf(t, sizeof t, "msg %d", i);
        (void)m17l_msgr_send_text(&A.msgr, GW, t, M17L_VIA_PACKET);
        R.texts_submitted++;
        run(7000u, true);
    }
    run(60000u, true);
    CHECK(R.n_texts >= R.texts_submitted);
}

static void test_malformed_inputs(void)
{
    reset_harness(8);
    set_fix(32.0, 34.0, 0, 0xFFFFu);
    R.pos.sats = 99;                     /* not a GGA value: unknown, never clamped */
    R.pos.alt_m = 100000;
    R.pos.speed_kmh = 4000;
    R.dev.bat_mv = 50000;
    R.dev.bat_pct = 140;
    CHECK(share(M17L_SHARE_DIRECTED, GW, M17L_LOCFMT_D1, true));
    run(320000u, true);
    CHECK(R.n_pos >= 1 && R.n_tel == 1);
    m17l_dt1_t t;
    CHECK(m17l_dt1_decode(R.tel_pkt + 6, M17L_DT1_LEN, &t) == M17L_DT1_OK);
    CHECK(t.sats == M17L_DT1_U8_UNKNOWN && t.bat_mv == M17L_DT1_UNKNOWN && t.bat_pct == M17L_DT1_U8_UNKNOWN);
    /* a latitude outside the field: no report (D1 refuses it), nothing invented */
    R.pos.lat_e7 = 910000000;
    unsigned n = R.n_pos;
    run(600000u, true);
    CHECK(R.n_pos == n && TX()->c.no_data >= 1);
    /* the same with v1 (the legacy body check refuses it too) */
    CHECK(share(M17L_SHARE_DIRECTED, GW, M17L_LOCFMT_V1, false));
    run(600000u, true);
    CHECK(R.n_pos == n);
}

/* ---------------------------------------------------------------- endurance */
typedef struct { unsigned pos, tel, recs_pos, recs_tel, failed, refused, deferred_busy, deferred_budget, cancelled; } tally_t;

static void add_tally(tally_t *s)
{
    const m17l_rtx_counts_t *c = &TX()->c;
    s->recs_pos += c->recs[0];
    s->recs_tel += c->recs[1];
    s->failed += c->failed[0] + c->failed[1];
    s->refused += c->refused[0] + c->refused[1];
    s->deferred_busy += c->deferred_busy;
    s->deferred_budget += c->deferred_budget;
    s->cancelled += c->not_armed + c->no_data;
}

static int endurance(const char *path, unsigned hours, bool quiet)
{
    if (path != NULL)
        R.log = fopen(path, "w");
    reset_harness(20261221u);
    double lat = 32.0853, lon = 34.7818, course = 0;
    unsigned kmh = 0, acct = 0, commits_mismatch = 0, reboots = 0, cfg_changes = 0, msgs = 0;
    uint32_t busy_until = 0, gps_loss_until = 0, stale_until = 0, rearm_at = 0, next_cfg = 1800000u;
    uint32_t next_reboot = 5u * HOUR_MS, next_msg = 600000u, burst_until = 0;
    unsigned cfg_step = 0, boot_commits = 0;
    tally_t tl;
    memset(&tl, 0, sizeof tl);
    R.dev.lq_have = true;
    rearm_at = R.t + 120000u;            /* the operator turns sharing on two minutes after power-up */
    uint32_t end = R.t + hours * HOUR_MS;
    while ((int32_t)(R.t - end) < 0) {
        uint32_t cyc = (R.t / 60000u) % 110u;    /* 40 min stationary, 30 min walking, 40 min in a vehicle */
        if ((R.t % 1000u) < 50u) {
            if (cyc < 40u) {
                kmh = 0;
            } else if (cyc < 70u) {
                kmh = 4u + rnd() % 2u;
                if (rnd() % 120u == 0u)
                    course = fmod(course + 30.0 + rnd() % 60u, 360.0);
            } else {
                kmh = 40u + rnd() % 50u;
                if (rnd() % 90u == 0u)
                    course = fmod(course + 60.0 + rnd() % 60u, 360.0);
            }
            double m = kmh / 3.6;
            lat += m * cos(course * PI_D / 180.0) / 111195.0;
            lon += m * sin(course * PI_D / 180.0) / (111195.0 * cos(lat * PI_D / 180.0));
            if (lon > 180.0)
                lon -= 360.0;
            bool lost = (int32_t)(R.t - gps_loss_until) < 0, stale = (int32_t)(R.t - stale_until) < 0;
            if (!lost) {
                uint32_t keep_fix = R.pos.fix_ms;
                set_fix(lat, lon, (uint16_t)kmh, kmh == 0u ? 0xFFFFu : (uint16_t)course % 360u);
                if (stale)
                    R.pos.fix_ms = keep_fix;     /* the receiver stops updating: the fix ages */
                R.pos.sats = (uint8_t)(5u + rnd() % 8u);
                if ((R.t / 600000u) % 7u == 3u)
                    R.pos.gsa_mode = 2;          /* a 2D fix for ten minutes now and then */
                R.pos.alt_m = 20 + (int32_t)(rnd() % 40u);
                if (rnd() % 500u == 0u)
                    R.pos.sats = 99;             /* malformed sentence values */
            } else {
                R.pos.have = false;
                R.pos.gps_on = rnd() % 2u == 0u;
            }
            R.dev.bat_mv = (uint16_t)(7000u + rnd() % 900u);
            R.dev.bat_pct = (uint8_t)(rnd() % 50u == 0u ? 0u : 40u + rnd() % 50u);
            R.dev.rssi_last = (int16_t)(-80 - (int)(rnd() % 40u));
            R.dev.heard_ms = now_ms() - rnd() % 120000u;
            if (rnd() % 10800u == 0u) {          /* a GPS loss about every 3 h */
                gps_loss_until = R.t + 60000u + rnd() % 300000u;
            }
            if (rnd() % 10800u == 0u)
                stale_until = R.t + 30000u + rnd() % 90000u;
            /* calls and PTT: about 10 % of the time */
            if ((int32_t)(R.t - busy_until) >= 0 && rnd() % 100u < 2u)
                busy_until = R.t + 5000u + rnd() % 40000u;
            R.busy = (int32_t)(R.t - busy_until) < 0;
            R.fail_pct = (int32_t)(R.t - burst_until) < 0 ? 60u : 3u;
            if (rnd() % 7200u == 0u)
                burst_until = R.t + 300000u;     /* a crowded channel for 5 min */
        }
        if ((int32_t)(R.t - next_msg) >= 0 && R.shared) {
            char t[20];
            snprintf(t, sizeof t, "endurance %u", msgs++);
            (void)m17l_msgr_send_text(&A.msgr, GW, t, M17L_VIA_PACKET);
            R.texts_submitted++;
            next_msg = R.t + 300000u + rnd() % 900000u;
        }
        if (rearm_at != 0u && (int32_t)(R.t - rearm_at) >= 0) {
            static const uint8_t modes[] = { M17L_SHARE_DIRECTED, M17L_SHARE_DIRECTED, M17L_SHARE_BROADCAST };
            uint8_t md = modes[cfg_step % 3u];
            (void)share(md, (cfg_step / 3u) % 2u ? GW2 : GW, (uint8_t)(cfg_step % 2u), true);
            rearm_at = 0;
        }
        if ((int32_t)(R.t - next_cfg) >= 0 && R.shared) {
            m17l_rcfg_t c = A.rc23.dry.pol.cfg;
            switch (cfg_step++ % 6u) {
            case 0: c.loc_format ^= 1u; break;
            case 1: c.mode = M17L_RMODE_FIXED; c.fixed_s = 10; break;     /* asks for 360 per hour */
            case 2: c.mode = M17L_RMODE_ADAPTIVE; c.devtel_s = 600; break;
            case 3: c.gateway = c.gateway == GW ? GW2 : GW; break;       /* a new peer: confirmed again */
            case 4: c.sharing = M17L_SHARE_BROADCAST; break;             /* the operator's explicit choice */
            default: c.sharing = M17L_SHARE_DIRECTED; c.devtel_s = 300; break;
            }
            if (m17l_apps_rc23_set_cfg(&A, &c) == 0) {
                cfg_changes++;
                if (TX()->armed_dst == 0u) {
                    R.shared = false;
                    rearm_at = R.t + 30000u + rnd() % 120000u;   /* the operator confirms after a while */
                }
            }
            next_cfg = R.t + 1800000u + rnd() % 3600000u;
        }
        if ((int32_t)(R.t - next_reboot) >= 0) {
            add_tally(&tl);
            if (A.rc23.dry.pol.commits_pos + A.rc23.dry.pol.commits_tel !=
                TX()->c.sent[0] + TX()->c.sent[1])
                commits_mismatch++;
            acct += TX()->c.acct_errors;
            boot_commits += A.rc23.dry.pol.commits_pos;
            boot();
            reboots++;
            if (rnd() % 10u < 8u)
                rearm_at = R.t + 60000u + rnd() % 540000u;   /* sometimes the operator leaves it Off */
            next_reboot = R.t + 3u * HOUR_MS + rnd() % (4u * HOUR_MS);
        }
        R.t += 50u;
        m17l_apps_poll(&A);
    }
    add_tally(&tl);
    if (A.rc23.dry.pol.commits_pos + A.rc23.dry.pol.commits_tel != TX()->c.sent[0] + TX()->c.sent[1])
        commits_mismatch++;
    acct += TX()->c.acct_errors;
    boot_commits += A.rc23.dry.pol.commits_pos;
    int bad = 0;
    if (R.max_pos_hour > 120u || R.max_tel_hour > 12u || R.tx_disabled != 0u || R.tx_busy != 0u || R.dup_ids != 0u ||
        R.bad_frames != 0u || R.f_dst != 0u || acct != 0u || commits_mismatch != 0u || boot_commits != R.n_pos)
        bad = 1;
    if (!quiet || bad)
        printf("{\"hours\":%u,\"reboots\":%u,\"config_changes\":%u,\"recommended_pos\":%u,\"recommended_tel\":%u,"
               "\"sent_pos\":%u,\"sent_tel\":%u,\"failed\":%u,\"refused\":%u,\"deferred_busy_checks\":%u,"
               "\"deferred_budget_checks\":%u,\"cancelled\":%u,\"max_pos_rolling_hour\":%u,\"max_tel_rolling_hour\":%u,"
               "\"duplicates\":%u,\"budget_accounting_errors\":%u,\"commit_mismatch\":%u,"
               "\"tx_while_sharing_disabled\":%u,\"tx_while_radio_busy\":%u,\"bad_frames\":%u,\"f_dst\":%u,"
               "\"texts_submitted\":%u,\"texts_on_air\":%u}\n",
               hours, reboots, cfg_changes, tl.recs_pos, tl.recs_tel, R.n_pos, R.n_tel, tl.failed, tl.refused,
               tl.deferred_busy, tl.deferred_budget, tl.cancelled, R.max_pos_hour, R.max_tel_hour, R.dup_ids, acct,
               commits_mismatch, R.tx_disabled, R.tx_busy, R.bad_frames, R.f_dst, R.texts_submitted, R.n_texts);
    if (R.log != NULL)
        fclose(R.log);
    R.log = NULL;
    return bad;
}

int main(int argc, char **argv)
{
    (void)m17l_addr_parse("4X1XYZ", &ME);
    (void)m17l_addr_parse("4X1ABC", &GW);
    (void)m17l_addr_parse("4Z5GW", &GW2);
    if (argc == 4 && strcmp(argv[1], "--endurance") == 0)
        return endurance(argv[2], (unsigned)atoi(argv[3]), false);
    test_off_and_opt_in();
    test_d1_broadcast_and_dt1();
    test_accounting();
    test_busy_gps_and_superseded();
    test_peer_change_and_reboot();
    test_budget();
    test_legacy_and_messages();
    test_malformed_inputs();
    CHECK(endurance(NULL, 6, true) == 0);
    printf("test_m17l_rtx: %d checks, %d failed\n", checks, fails);
    return fails != 0;
}
