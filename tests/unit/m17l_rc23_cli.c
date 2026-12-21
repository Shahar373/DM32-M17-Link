/* SPDX-License-Identifier: MIT */
/* A line-oriented driver of the D1 / DT1 / callsign C code for the Python interoperability test
 * (tests/sdk/test_rc23_firmware_codecs.py). HOST only. One command per line, "u" for unknown:
 *   d1e fix lat_e7 lon_e7 age_s alt_m speed_cmps course_cdeg acc_cm   -> 24 hex digits | E<code>
 *   d1d <hex>                                                         -> fix lat lon age alt speed course acc | E<code>
 *   t1e role mv pct chg gps sats kind rssi age tag caps pwr uptime    -> hex | E<code>
 *   t1d <hex>                                                         -> the same 13 fields | E<code>
 *   cs <callsign> -> address | E<code>          tag <address> -> CRC-16 tag
 */
#include "m17l_d1.h"
#include "m17l_dt1.h"
#include "m17l_rcfg.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static long long num(const char *s, long long unknown) { return strcmp(s, "u") == 0 ? unknown : strtoll(s, NULL, 10); }

static void put_hex(const uint8_t *b)
{
    for (int i = 0; i < 12; i++)
        printf("%02x", b[i]);
    printf("\n");
}

static int get_hex(const char *s, uint8_t *b, uint32_t *n)
{
    size_t l = strlen(s);
    if (l % 2 || l > 64)
        return -1;
    for (size_t i = 0; i < l / 2; i++) {
        unsigned v;
        if (sscanf(s + 2 * i, "%2x", &v) != 1)
            return -1;
        b[i] = (uint8_t)v;
    }
    *n = (uint32_t)(l / 2);
    return 0;
}

static void out_u(uint32_t v, uint32_t unk, const char *sep)
{
    if (v == unk)
        printf("u%s", sep);
    else
        printf("%" PRIu32 "%s", v, sep);
}

int main(void)
{
    char line[512], *a[16];
    while (fgets(line, sizeof line, stdin)) {
        int n = 0;
        for (char *t = strtok(line, " \t\r\n"); t && n < 16; t = strtok(NULL, " \t\r\n"))
            a[n++] = t;
        if (n == 0)
            continue;
        uint8_t b[32];
        uint32_t bl = 0;
        int rc;
        if (strcmp(a[0], "d1e") == 0 && n == 9) {
            m17l_d1_t d = {(uint8_t)num(a[1], 0), (int32_t)num(a[2], 0), (int32_t)num(a[3], 0),
                           (uint32_t)num(a[4], M17L_D1_UNKNOWN), (int32_t)num(a[5], M17L_D1_ALT_UNKNOWN),
                           (uint32_t)num(a[6], M17L_D1_UNKNOWN), (uint32_t)num(a[7], M17L_D1_UNKNOWN),
                           (uint32_t)num(a[8], M17L_D1_UNKNOWN)};
            if ((rc = m17l_d1_encode(&d, b)) != 0) printf("E%d\n", rc); else put_hex(b);
        } else if (strcmp(a[0], "d1d") == 0 && n == 2) {
            m17l_d1_rx_t r;
            if (get_hex(a[1], b, &bl) != 0 || (rc = m17l_d1_decode(b, bl, &r)) != 0) {
                printf("E%d\n", get_hex(a[1], b, &bl) != 0 ? -99 : m17l_d1_decode(b, bl, &r));
                continue;
            }
            printf("%u %" PRId32 " %" PRId32 " ", r.fix, r.lat_e7, r.lon_e7);
            out_u(r.age_s, M17L_D1_UNKNOWN, " ");
            if (r.alt_m == M17L_D1_ALT_UNKNOWN) printf("u "); else printf("%" PRId32 " ", r.alt_m);
            out_u(r.speed_cmps, M17L_D1_UNKNOWN, " ");
            out_u(r.course_cdeg, M17L_D1_UNKNOWN, " ");
            printf("%u\n", r.acc_code);
        } else if (strcmp(a[0], "t1e") == 0 && n == 14) {
            m17l_dt1_t t = {(uint8_t)num(a[1], 0), (uint32_t)num(a[2], M17L_DT1_UNKNOWN),
                            (uint8_t)num(a[3], M17L_DT1_U8_UNKNOWN), (uint8_t)num(a[4], 3), (uint8_t)num(a[5], 3),
                            (uint8_t)num(a[6], M17L_DT1_U8_UNKNOWN), (uint8_t)num(a[7], 3),
                            (int16_t)num(a[8], M17L_DT1_RSSI_UNKNOWN), (uint32_t)num(a[9], M17L_DT1_UNKNOWN),
                            (uint16_t)num(a[10], 0), (uint16_t)num(a[11], 0), (uint8_t)num(a[12], 7),
                            (uint32_t)num(a[13], M17L_DT1_UNKNOWN)};
            if ((rc = m17l_dt1_encode(&t, b)) != 0) printf("E%d\n", rc); else put_hex(b);
        } else if (strcmp(a[0], "t1d") == 0 && n == 2) {
            m17l_dt1_t t;
            if (get_hex(a[1], b, &bl) != 0) { printf("E-99\n"); continue; }
            if ((rc = m17l_dt1_decode(b, bl, &t)) != 0) { printf("E%d\n", rc); continue; }
            printf("%u ", t.role);
            out_u(t.bat_mv, M17L_DT1_UNKNOWN, " ");
            out_u(t.bat_pct, 0xFF, " ");
            printf("%u %u ", t.charging, t.gps);
            out_u(t.sats, 0xFF, " ");
            printf("%u ", t.rssi_kind);
            if (t.rssi_dbm == M17L_DT1_RSSI_UNKNOWN) printf("u "); else printf("%d ", t.rssi_dbm);
            out_u(t.rssi_age_s, M17L_DT1_UNKNOWN, " ");
            printf("%u %u %u ", t.rssi_tag, t.caps, t.tx_power);
            out_u(t.uptime_s, M17L_DT1_UNKNOWN, "\n");
        } else if (strcmp(a[0], "cs") == 0 && n == 2) {
            uint64_t v;
            if ((rc = m17l_rcfg_callsign(a[1], &v)) != 0) printf("E%d\n", rc); else printf("%" PRIu64 "\n", v);
        } else if (strcmp(a[0], "tag") == 0 && n == 2) {
            printf("%u\n", m17l_dt1_tag(strtoull(a[1], NULL, 10)));
        } else {
            printf("E-98\n");
        }
        fflush(stdout);
    }
    return 0;
}
