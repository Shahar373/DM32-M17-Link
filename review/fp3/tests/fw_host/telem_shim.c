/* SPDX-License-Identifier: MIT */
/* FP3 review: the handheld's report builder and its receiver, called from Python with raw values. HOST only. */
#include "m17l_rtel.h"
#include "m17l_rtx.h"

#include <string.h>

/* v: have receiver lat lon alt speed_kmh course fix_ms gps_on sats hdop10 gsa | bat_mv bat_pct pidx pcount lq rssi heard | uptime now */
int tx_build(int kind, int fmt, int id, const int64_t *v, uint64_t peer, uint8_t *out)
{
    m17l_rsrc_pos_t p = {.have = v[0], .receiver = v[1], .lat_e7 = (int32_t)v[2], .lon_e7 = (int32_t)v[3], .alt_m = (int32_t)v[4],
        .speed_kmh = (uint16_t)v[5], .course_deg = (uint16_t)v[6], .fix_ms = (uint32_t)v[7], .gps_on = v[8], .sats = (uint8_t)v[9],
        .hdop10 = (uint16_t)v[10], .gsa_mode = (uint8_t)v[11]};
    m17l_rsrc_dev_t d = {.bat_mv = (uint16_t)v[12], .bat_pct = (uint8_t)v[13], .power_idx = (uint8_t)v[14], .power_count = (uint8_t)v[15],
        .peer = peer, .lq_have = v[16], .rssi_last = (int16_t)v[17], .heard_ms = (uint32_t)v[18]};
    uint8_t b[M17L_VD_MSG_MAX];
    size_t n = m17l_rtx_build((uint8_t)kind, (uint8_t)fmt, (uint16_t)id, &p, &d, 0x3, (uint32_t)v[19], (uint32_t)v[20], b);
    memcpy(out, b, n);
    return (int)n;
}

static m17l_rtel_t RX;
void rx_init(uint64_t peer) { m17l_rtel_init(&RX); m17l_rtel_set_peer(&RX, peer); }
int rx_vd(uint64_t src, uint64_t dst, uint64_t own, const uint8_t *d, size_t n, uint32_t now) { return m17l_rtel_rx(&RX, src, dst, own, d, n, now); }
/* o: have_d1 fix lat lon fix_age(-1 unknown) stale alt speed course acc | have_dt1 role mv pct chg gps sats rssi rssi_age tag uptime ours */
void rx_snap(uint64_t own, uint32_t now, int64_t *o)
{
    m17l_rtel_snap_t s; m17l_rtel_snapshot(&RX, own, now, &s);
    int64_t v[] = {s.have_d1, s.d1.fix, s.d1.lat_e7, s.d1.lon_e7, (int32_t)s.d1_fix_age_s, s.d1_stale, s.d1.alt_m, s.d1.speed_cmps,
        s.d1.course_cdeg, s.d1.acc_code, s.have_dt1, s.dt1.role, s.dt1.bat_mv, s.dt1.bat_pct, s.dt1.charging, s.dt1.gps, s.dt1.sats,
        s.dt1.rssi_dbm, s.dt1.rssi_age_s, s.dt1.rssi_tag, s.dt1.uptime_s, s.rssi_ours};
    memcpy(o, v, sizeof v);
}
