/* SPDX-License-Identifier: MIT */
/* RC2.3 C4B: both radios' FIRMWARE code around a simulated channel, for the return telemetry tests. HOST only: no radio,
 * no RF. Built by tools/rc23/fw_rx.py from the RadioFoundry tree (firmware/_work/pr) and this repository's sources.
 *
 *   Gateway DM32:  KISS bytes from the Gateway -> m17link_port.c / m17_tnc.c (arming, TX rules, status) -> m17_engine.c
 *                  (the radio's packet encoder) -> M17 symbols -.
 *   SDR transmitter: IQ -> FM discriminator samples (Python) ----+-> air_softmodem.c / air_framer.c -> m17_air.c (sync, FEC,
 *   CRC, CAN filter) -> m17l_rf_apps_rx_packet (taken verbatim from m17l_rf_glue.c) -> m17l_apps.c ring, poll and dispatch
 *   -> m17l_rtel.c -> the snapshot the Peer page draws.
 *
 * What replaces hardware: the symbol pipe instead of two RF front ends, a clock set by the test, an operator who answers
 * "Host TX?" only on "confirm". Line protocol on stdin / stdout, one answer line per command. */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "air/air_softmodem.h"
#include "air/air_syms.h"
#include "m17/m17_engine.h"
#include "m17/m17_rx.h"

#include "m17l_apps.h"
#include "m17link_port.h"

#if !M17L_RC23_GWS1 || !M17L_RC23_TX || !CONFIG_M17LINK_KISS || !CONFIG_M17LINK_APPS
#error "build with the m17link-rc23-c4 switches (fw_rx.py)"
#endif

static uint32_t now;

/* ---- the handheld ---- */
static struct {
    air_softmodem_t modem;
    air_framer_t framer;
    m17_rx_t rx;
    uint8_t hard[M17_FRAME_SYMS / 4];
    int8_t soft[M17_FRAME_SYMS];
    uint64_t own;
    uint32_t t_us, sends, dispatched, ctl;
} hh;
static m17l_apps_t app;
static bool started;

/* the host port taps of the handheld's receiver: no host is attached to it */
bool m17link_tap_wanted(void) { return false; }
void m17link_tap_lsf(const uint8_t lsf[30]) { (void)lsf; }
void m17link_tap_stream(uint8_t n, const uint8_t chunk[5], uint16_t fn, const uint8_t pl[16], int errs, bool bad)
{
    (void)n, (void)chunk, (void)fn, (void)pl, (void)errs, (void)bad;
}
void m17link_tap_packet(const uint8_t lsf[30], const uint8_t *td, uint16_t len) { (void)lsf, (void)td, (void)len; hh.dispatched++; }
void m17link_tap_end(void) { }
static uint64_t addr48(const uint8_t *b)
{
    uint64_t v = 0;
    for (int i = 0; i < 6; i++)
        v = (v << 8) | b[i];
    return v;
}
#include "m17l_rf_link_stubs.inc"       /* the link quality hooks of this tree, as empty functions (fw_rx.py) */
#include "m17l_rf_apps_rx_packet.inc"   /* the firmware's own function, copied out of m17l_rf_glue.c by fw_rx.py */

static uint32_t h_send(void *c, uint64_t dst, uint8_t t, const uint8_t *d, size_t n)
{
    (void)c, (void)dst, (void)t, (void)d, (void)n;
    hh.sends++;                          /* a receipt or a report the handheld would send: the tests expect none */
    return 0;
}
static bool h_result(void *c, uint32_t *t, bool *s) { (void)c, (void)t, (void)s; return false; }
static uint64_t h_own(void *c) { (void)c; return hh.own; }
static uint32_t h_now(void *c) { (void)c; return now; }
static int16_t h_rssi(void *c) { (void)c; return M17L_LT_NO_RSSI; }
static void chunk(const air_chunk_t *c, void *ctx) { air_framer_rx(ctx, c); }

static bool hh_start(uint64_t own, uint64_t peer, unsigned can)
{
    memset(&hh, 0, sizeof hh);
    hh.own = own;
    hh.t_us = 1000000u;
    m17_rx_init(&hh.rx, NULL, NULL);
    m17_rx_set_can(&hh.rx, (uint8_t)can, true);
    air_framer_init(&hh.framer, &m17_air_mode, &hh.rx, hh.hard, hh.soft, M17_FRAME_SYMS);
    if (!air_softmodem_rx_open(&hh.modem, &m17_air_mode.profile, 8000, 0, 0, chunk, &hh.framer))
        return false;
    m17l_apps_ops_t o;
    memset(&o, 0, sizeof o);
    o.send_packet = h_send;
    o.packet_result = h_result;
    o.own = h_own;
    o.now_ms = h_now;
    o.rssi = h_rssi;
    m17l_apps_init(&app, &o);
    m17l_rcfg_t cfg;
    m17l_rcfg_defaults(&cfg);
    cfg.gateway = peer;                  /* what Location > Gateway sets: the only station reports are taken from */
    started = m17l_apps_rc23_set_cfg(&app, &cfg) == 0;
    return started;
}

/* symbols straight into the framer, as the modem chip's provider hands them over */
static void hh_symbols(const uint8_t *syms, unsigned nbytes)
{
    for (unsigned at = 0; at + 12 <= nbytes; at += 12) {
        int8_t soft[48];
        air_chunk_t c = { .t_us = hh.t_us, .nsyms = 48, .hard = syms + at, .soft = soft, .sync_at = -1 };
        for (uint16_t i = 0; i < 48; i++)
            soft[i] = (int8_t)(air_sym_level(air_sym_get(c.hard, i)) * 32);
        air_framer_rx(&hh.framer, &c);
        hh.t_us += 10000u;
    }
}

/* ---- the Gateway's DM32 ---- */
static struct {
    m17l_port_t port;
    uint64_t own;
    uint8_t can;
    uint32_t packets, busy_until, generation;
    bool ptt, reach;
} gw;

static uint32_t g_now(void *c) { (void)c; return now; }
static bool g_submit(void *c, uint64_t dst, uint8_t type, const uint8_t *data, size_t len)
{
    (void)c;
    static m17_engine_t tx;
    static uint8_t air[(M17_PACKET_MAX_FRAMES + 3) * M17_FRAME_SYMS / 4];
    m17_engine_cfg_t cfg = { .own = gw.own, .dst = dst, .can = gw.can, .tx_kind = M17_TX_PACKET };
    if (gw.ptt || (int32_t)(gw.busy_until - now) > 0)
        return false;                    /* the radio's one packet slot is taken, or its operator talks */
    m17_engine_init(&tx, &cfg, NULL, NULL);
    if (!m17_engine_tx_start(&tx, type, data, (uint16_t)len))
        return false;
    unsigned n = 0, k;
    while (n < sizeof air && (k = m17_engine_tx_read(&tx, air + n, (uint16_t)(sizeof air - n))) != 0)
        n += k;
    gw.packets++;
    gw.busy_until = now + n / 48u * 40u;
    if (gw.reach && started)
        hh_symbols(air, n);
    return true;
}
static void g_station(void *c, uint64_t *own, uint8_t *can, uint32_t *gen)
{
    (void)c;
    *own = gw.own;
    *can = gw.can;
    *gen = gw.generation;
}
static void g_status(void *c, m17_tnc_radio_t *r)
{
    (void)c;
    r->valid = M17_TNC_RS_BUSY | M17_TNC_RS_INHIBIT | M17_TNC_RS_CHANNEL;
    r->busy = gw.ptt || (int32_t)(gw.busy_until - now) > 0;
    r->ended_well = true;
}
static int8_t g_rssi(void *c) { (void)c; return (int8_t)M17L_META_RSSI_UNKNOWN; }

/* ---- commands ---- */
static size_t hex(const char *s, uint8_t *b, size_t max)
{
    size_t n = 0;
    unsigned v;
    while (n < max && sscanf(s, "%2x", &v) == 1) {
        b[n++] = (uint8_t)v;
        s += 2;
    }
    return n;
}

static void snap(void)
{
    static const char *const VIEW[] = { "unknown", "connected", "degraded", "disconnected", "stale", "not_configured" };
    static const char *const F[] = { "host", "radio", "service", "internet", "telegram" };
    m17l_rtel_snap_t s;
    const m17l_rtel_t *r = m17l_apps_rc23_rx(&app);
    m17l_rtel_snapshot(r, hh.own, now, &s);              /* the call m17link_rc23_ui.c makes for the Peer page */
    printf("{\"have_gws1\":%d,\"gws1_age\":%" PRId32 ",\"status_age\":%d,\"epoch\":%d,\"restarted\":%d", s.have_gws1,
           s.have_gws1 ? (int32_t)s.gws1_rx_age_s : -1, s.have_gws1 ? s.gws1.status_age_s : -1,
           s.have_gws1 ? s.gws1.boot_epoch : -1, s.gws1_restarted);
    for (unsigned f = 0; f < 5; f++)
        printf(",\"%s\":\"%s\"", F[f],
               VIEW[m17l_gws1_view(s.have_gws1 ? &s.gws1 : NULL, f, s.have_gws1 ? s.gws1_rx_age_s : UINT32_MAX)]);
    printf(",\"have_d1\":%d,\"d1_stale\":%d,\"fix\":%d,\"lat_e7\":%" PRId32 ",\"lon_e7\":%" PRId32 ",\"d1_age\":%" PRId32
           ",\"have_dt1\":%d,\"dt1_stale\":%d,\"dt1_age\":%" PRId32 ",\"uptime\":%" PRId64 ",\"rssi_ours\":%d",
           s.have_d1, s.have_d1 && s.d1_stale, s.have_d1 ? s.d1.fix : -1, s.have_d1 ? s.d1.lat_e7 : 0,
           s.have_d1 ? s.d1.lon_e7 : 0, s.have_d1 ? (int32_t)s.d1_rx_age_s : -1, s.have_dt1, s.have_dt1 && s.dt1_stale,
           s.have_dt1 ? (int32_t)s.dt1_rx_age_s : -1,
           s.have_dt1 && s.dt1.uptime_s != M17L_DT1_UNKNOWN ? (int64_t)s.dt1.uptime_s : (int64_t)-1, s.rssi_ours);
    static const char *const RES[] = { "pass", "d1", "dt1", "dup", "older", "not_for_us", "no_peer", "other_src",
                                       "bad_version", "malformed", "truncated", "gws1" };
    for (unsigned i = 0; i < sizeof RES / sizeof RES[0]; i++)
        printf(",\"n_%s\":%u", RES[i], (unsigned)r->c.n[i]);
    printf(",\"crc_ok\":%u,\"can_reject\":%u,\"dispatched\":%u,\"sends\":%u,\"gw_packets\":%u,\"gw_rejected\":%u}\n",
           (unsigned)hh.rx.pkt_stats.crc_ok, (unsigned)hh.rx.pkt_stats.can_reject, (unsigned)hh.dispatched,
           (unsigned)hh.sends, (unsigned)gw.packets, (unsigned)gw.port.c.tx_rejected_lsf);
}

int main(void)
{
    static char line[8192];
    static uint8_t buf[4096];
    while (fgets(line, sizeof line, stdin)) {
        uint64_t a, b;
        unsigned u, on;
        if (sscanf(line, "now %u", &u) == 1) {
            now = u;
            if (started)
                m17l_apps_poll(&app);
            puts("ok");
        } else if (sscanf(line, "hh %" SCNx64 " %" SCNx64 " %u", &a, &b, &u) == 3) {
            puts(hh_start(a, b, u) ? "ok" : "failed");
        } else if (sscanf(line, "gw %" SCNx64 " %u", &a, &u) == 2) {
            m17l_ops_t o;
            memset(&o, 0, sizeof o);
            memset(&gw, 0, sizeof gw);
            gw.own = a;
            gw.can = (uint8_t)u;
            gw.reach = true;
            gw.generation = 1;
            o.now_ms = g_now;
            o.submit_packet = g_submit;
            o.station = g_station;
            o.radio_status = g_status;
            o.rx_rssi = g_rssi;
            m17_tnc_config_t cfg = { .capabilities = M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_PACKET,
                                     .max_tx_seconds = 10, .firmware = "RadioFoundry+M17Link", .profile = "m17link" };
            m17l_port_init(&gw.port, &o, &cfg);
            puts("ok");
        } else if (strncmp(line, "feed ", 5) == 0) {     /* the host's bytes in, the radio's bytes out */
            m17l_port_feed(&gw.port, buf, hex(line + 5, buf, sizeof buf));
            goto out;
        } else if (strncmp(line, "read", 4) == 0) {
out:
            m17l_port_poll(&gw.port);
            size_t n = m17l_port_output(&gw.port, buf, sizeof buf);
            printf("out ");
            for (size_t i = 0; i < n; i++)
                printf("%02x", buf[i]);
            printf("\n");
        } else if (strncmp(line, "confirm", 7) == 0) {   /* the radio operator answers "Host TX?" with yes */
            m17l_port_confirm(&gw.port, true);
            m17l_port_poll(&gw.port);
            puts(m17l_port_armed(&gw.port) ? "ok" : "not_armed");
        } else if (sscanf(line, "ptt %u", &on) == 1) {
            gw.ptt = on != 0;
            puts("ok");
        } else if (sscanf(line, "reach %u", &on) == 1) { /* 0: the handheld is out of range */
            gw.reach = on != 0;
            puts("ok");
        } else if (strncmp(line, "disc ", 5) == 0) {     /* discriminator samples, 8000 per second, int16 LE file */
            line[strcspn(line, "\n")] = 0;
            FILE *f = fopen(line + 5, "rb");
            int16_t s[256];
            size_t n;
            while (f && (n = fread(s, 2, 256, f)) > 0) {
                air_softmodem_rx(&hh.modem, s, (uint16_t)n, hh.t_us);
                hh.t_us += (uint32_t)n * 125u;
            }
            puts(f ? "ok" : "no file");
            if (f)
                fclose(f);
        } else if (strncmp(line, "snap", 4) == 0) {
            m17l_apps_poll(&app);
            snap();
        } else {
            puts("E?");
        }
        fflush(stdout);
    }
    return 0;
}
