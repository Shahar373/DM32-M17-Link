/* SPDX-License-Identifier: MIT */
/* A line-oriented driver of the handheld's RC2.3 receiver with GWS1 (m17l_rtel, M17L_RC23_GWS1=1) for the Python
 * end-to-end tests of the simulated return path (gateway/tests/integration/test_rc23_c4.py). HOST only.
 * Addresses are hex M17 addresses. One command per line:
 *   peer <addr> | own <addr>                -> ok
 *   rx <src> <lsf_dst> <now_ms> <vd hex>    -> result name
 *   snap <now_ms>                           -> gws1 <0|1> age <s|u> restart <0|1> host <v> radio <v> service <v>
 *                                              internet <v> telegram <v> pos <code|u> d1 <0|1> fix <code|u> dt1 <0|1>
 *                                              rssi_ours <0|1> uptime <s|u>
 *   dec <hex>                               -> 12 field codes | E<code>
 * View names: unknown connected degraded disconnected stale not_configured. */
#include "m17l_gws1.h"
#include "m17l_rtel.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if !M17L_RC23_GWS1
#error "build with -DM17L_RC23_GWS1=1"
#endif

static const char *const RES[] = { "pass", "d1", "dt1", "dup", "older", "not_for_us", "no_peer", "other_src",
                                   "bad_version", "malformed", "truncated", "gws1" };
static const char *const VIEW[] = { "unknown", "connected", "degraded", "disconnected", "stale", "not_configured" };

static size_t hex(const char *s, uint8_t *b, size_t max)
{
    size_t n = 0;
    while (s[0] && s[1] && n < max) {
        unsigned v;
        if (sscanf(s, "%2x", &v) != 1)
            break;
        b[n++] = (uint8_t)v;
        s += 2;
    }
    return n;
}

int main(void)
{
    static m17l_rtel_t r;
    uint64_t own = 0;
    char line[512], a[64], b[64], h[300];
    m17l_rtel_init(&r);
    while (fgets(line, sizeof line, stdin)) {
        unsigned long now;
        uint8_t buf[128];
        if (sscanf(line, "peer %63s", a) == 1) {
            m17l_rtel_set_peer(&r, strtoull(a, NULL, 16));
            puts("ok");
        } else if (sscanf(line, "own %63s", a) == 1) {
            own = strtoull(a, NULL, 16);
            puts("ok");
        } else if (sscanf(line, "rx %63s %63s %lu %299s", a, b, &now, h) == 4) {
            size_t n = hex(h, buf, sizeof buf);
            puts(RES[m17l_rtel_rx(&r, strtoull(a, NULL, 16), strtoull(b, NULL, 16), own, buf, n, (uint32_t)now)]);
        } else if (sscanf(line, "snap %lu", &now) == 1) {
            m17l_rtel_snap_t s;
            m17l_rtel_snapshot(&r, own, (uint32_t)now, &s);
            uint32_t age = s.have_gws1 ? s.gws1_rx_age_s : UINT32_MAX;
            printf("gws1 %d age ", s.have_gws1);
            if (s.have_gws1)
                printf("%" PRIu32, age);
            else
                printf("u");
            printf(" restart %d", s.gws1_restarted);
            static const char *const F[] = { "host", "radio", "service", "internet", "telegram" };
            for (unsigned f = 0; f < 5; f++)
                printf(" %s %s", F[f], VIEW[m17l_gws1_view(s.have_gws1 ? &s.gws1 : NULL, f, age)]);
            if (s.have_gws1)
                printf(" pos %u", s.gws1.pos_src);
            else
                printf(" pos u");
            printf(" d1 %d fix ", s.have_d1);
            if (s.have_d1)
                printf("%u", s.d1.fix);
            else
                printf("u");
            printf(" dt1 %d rssi_ours %d uptime ", s.have_dt1, s.rssi_ours);
            if (s.have_dt1 && s.dt1.uptime_s != M17L_DT1_UNKNOWN)
                printf("%" PRIu32 "\n", s.dt1.uptime_s);
            else
                printf("u\n");
        } else if (sscanf(line, "dec %299s", h) == 1) {
            m17l_gws1_t g;
            size_t n = hex(h, buf, sizeof buf);
            int e = m17l_gws1_decode(buf, (uint32_t)n, &g);
            if (e != 0)
                printf("E%d\n", e);
            else
                printf("%u %u %u %u %u %u %u %u %u %u %u\n", g.host, g.radio, g.service, g.internet, g.telegram,
                       g.pos_src, g.status_age_s, g.caps, g.sw_major, g.sw_minor, g.boot_epoch);
        } else {
            puts("E?");
        }
        fflush(stdout);
    }
    return 0;
}
