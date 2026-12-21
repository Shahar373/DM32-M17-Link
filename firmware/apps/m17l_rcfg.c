/* SPDX-License-Identifier: MIT */
#include "m17l_rcfg.h"

#include <string.h>

static const char CS[] = " ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/.";

void m17l_rcfg_defaults(m17l_rcfg_t *c)
{
    memset(c, 0, sizeof *c);
    c->sharing = M17L_SHARE_OFF;
    c->gateway = 0;
    c->loc_format = M17L_LOCFMT_V1;
    c->mode = M17L_RMODE_ADAPTIVE;
    c->fixed_s = 60;
    c->stationary_s = 300;
    c->walking_s = 60;
    c->vehicle_s = 30;
    c->event_min_s = 10;
    c->devtel = false;
    c->devtel_s = 300;
    c->lowbat = M17L_LOWBAT_REDUCE;
}

static bool in(uint16_t v, uint16_t lo, uint16_t hi) { return v >= lo && v <= hi; }

static bool station(uint64_t a) { return a != 0 && a <= M17L_RCFG_ADDR_MAX; }

int m17l_rcfg_check(const m17l_rcfg_t *c)
{
    if (c == NULL)
        return M17L_RCFG_E_ARG;
    if (c->sharing > M17L_SHARE_BROADCAST || c->loc_format > M17L_LOCFMT_D1 || c->mode > M17L_RMODE_ADAPTIVE ||
        c->lowbat > M17L_LOWBAT_REDUCE)
        return M17L_RCFG_E_ENUM;
    if (c->sharing == M17L_SHARE_DIRECTED && !station(c->gateway))
        return M17L_RCFG_E_GATEWAY;
    if (c->gateway != 0 && !station(c->gateway))
        return M17L_RCFG_E_GATEWAY;
    if (!in(c->fixed_s, 10, 3600) || !in(c->stationary_s, 60, 3600) || !in(c->walking_s, 10, 600) ||
        !in(c->vehicle_s, 10, 600) || !in(c->event_min_s, 10, 120) || !in(c->devtel_s, 300, 3600))
        return M17L_RCFG_E_INTERVAL;
    return M17L_RCFG_OK;
}

int m17l_rcfg_callsign(const char *text, uint64_t *addr)
{
    if (text == NULL || addr == NULL)
        return M17L_RCFG_E_ARG;
    size_t n = strlen(text);
    while (n > 0 && text[n - 1] == ' ')
        n--;
    while (n > 0 && *text == ' ') {
        text++;
        n--;
    }
    if (n == 0 || n > 9)
        return M17L_RCFG_E_CALLSIGN;
    uint64_t v = 0;
    for (size_t i = n; i-- > 0;) {
        char ch = text[i];
        if (ch >= 'a' && ch <= 'z')
            ch = (char)(ch - 'a' + 'A');
        const char *p = ch != '\0' ? strchr(CS, ch) : NULL;
        if (p == NULL)
            return M17L_RCFG_E_CALLSIGN;
        v = v * 40u + (uint64_t)(p - CS);
    }
    if (!station(v))
        return M17L_RCFG_E_CALLSIGN;
    *addr = v;
    return M17L_RCFG_OK;
}

uint64_t m17l_rcfg_dst(const m17l_rcfg_t *c)
{
    if (m17l_rcfg_check(c) != M17L_RCFG_OK)
        return 0;
    switch (c->sharing) {
    case M17L_SHARE_DIRECTED:
        return c->gateway;               /* never broadcast as a fallback */
    case M17L_SHARE_BROADCAST:
        return M17L_RCFG_BCAST;
    default:
        return 0;
    }
}
