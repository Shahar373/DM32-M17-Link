/* SPDX-License-Identifier: MIT */
/* GWS1 decoder: see m17l_gws1.h. */
#include "m17l_gws1.h"

#include <stddef.h>
#include <string.h>

#include "m17l_bits.h"

/* Linked only where it is used: the experimental C4 profile, or a host test of the codec alone */
#if M17L_RC23_GWS1 || M17L_GWS1_CODEC

int m17l_gws1_decode(const uint8_t *body, uint32_t n, m17l_gws1_t *out)
{
    if (body == NULL || out == NULL)
        return M17L_GWS1_E_ARG;
    if (n != M17L_GWS1_LEN)
        return M17L_GWS1_E_LEN;
    m17l_bitr_t r;
    m17l_bitr_init(&r, body, M17L_GWS1_LEN);
    uint32_t ver = m17l_bits_get(&r, 2), host = m17l_bits_get(&r, 2), radio = m17l_bits_get(&r, 2),
             svc = m17l_bits_get(&r, 2), inet = m17l_bits_get(&r, 2), tg = m17l_bits_get(&r, 2),
             pos = m17l_bits_get(&r, 3), age = m17l_bits_get(&r, 6), caps = m17l_bits_get(&r, 8),
             maj = m17l_bits_get(&r, 4), min = m17l_bits_get(&r, 4), boot = m17l_bits_get(&r, 4);
    if (ver != 0u)
        return M17L_GWS1_E_VERSION;
    if (pos > (uint32_t)M17L_GWS1_POS_SIMULATED)
        return M17L_GWS1_E_RANGE;
    if (tg != M17L_GWS1_H_UNKNOWN && (caps & M17L_GWS1_CAP_TELEGRAM) == 0u)
        return M17L_GWS1_E_RANGE;
    m17l_gws1_t o;
    memset(&o, 0, sizeof o);
    o.host = (uint8_t)host;
    o.radio = (uint8_t)radio;
    o.service = (uint8_t)svc;
    o.internet = (uint8_t)inet;
    o.telegram = (uint8_t)tg;
    o.pos_src = (uint8_t)pos;
    o.status_age_s = age == 63u ? M17L_GWS1_AGE_UNKNOWN : (uint16_t)(age * 2u);
    o.caps = (uint8_t)(caps & M17L_GWS1_CAPS_KNOWN);
    o.sw_major = maj == 15u ? M17L_GWS1_VER_UNKNOWN : (uint8_t)maj;
    o.sw_minor = min == 15u ? M17L_GWS1_VER_UNKNOWN : (uint8_t)min;
    o.boot_epoch = (uint8_t)boot;
    *out = o;
    return M17L_GWS1_OK;
}

m17l_gws1_view_t m17l_gws1_view(const m17l_gws1_t *g, unsigned field, uint32_t rx_age_s)
{
    if (g == NULL || field > 4u || rx_age_s == UINT32_MAX)
        return M17L_GWS1_V_UNKNOWN;
    const uint8_t codes[5] = {g->host, g->radio, g->service, g->internet, g->telegram};
    if (field == 4u && (g->caps & M17L_GWS1_CAP_TELEGRAM) == 0u)
        return M17L_GWS1_V_NOT_CONFIGURED;
    int known = g->status_age_s != M17L_GWS1_AGE_UNKNOWN && g->status_age_s != M17L_GWS1_AGE_OLDER_S;
    uint32_t age = known ? rx_age_s + g->status_age_s : rx_age_s;
    if (age > M17L_GWS1_STALE_S || (known && age < rx_age_s))
        return M17L_GWS1_V_STALE;
    uint8_t c = codes[field];
    if (c == M17L_GWS1_H_UNKNOWN || (!known && c == M17L_GWS1_H_OK))
        return M17L_GWS1_V_UNKNOWN;
    return (m17l_gws1_view_t)c;
}
#endif
