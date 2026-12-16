/* SPDX-License-Identifier: MIT */
/* m17l_conv_store_t on M17P (research adapter, Phase 18B.4). See m17p_conv_store.h. HOST only. */
#include "m17p_conv_store.h"

static bool rd(void *ctx, uint8_t rec, uint8_t *buf, size_t cap, size_t *len)
{
    m17p_conv_store_t *ps = (m17p_conv_store_t *)ctx;
    uint16_t n = 0;
    ps->reads++;
    int r = m17s_get(ps->s, M17P_T_IMAGE, rec, buf, (uint16_t)(cap > 0xFFFFu ? 0xFFFFu : cap), &n, NULL);
    ps->last_err = r;
    if (r != M17S_OK) {
        if (r != M17S_ERR_NOENT) {
            ps->failures++;
        }
        return false;
    }
    *len = n;
    return true;
}

static bool wr(void *ctx, uint8_t rec, const uint8_t *buf, size_t len)
{
    m17p_conv_store_t *ps = (m17p_conv_store_t *)ctx;
    ps->writes++;
    if (len > m17s_max_payload(ps->s)) {
        ps->failures++;
        ps->last_err = M17S_ERR_TOOBIG;
        return false;
    }
    int r = m17s_put(ps->s, M17P_T_IMAGE, rec, 1, buf, (uint16_t)len);
    ps->last_err = r;
    if (r != M17S_OK) {
        ps->failures++;
    }
    return r == M17S_OK;
}

void m17p_conv_store_init(m17p_conv_store_t *ps, m17s_t *s, m17l_conv_store_t *ops)
{
    ps->s = s;
    ps->reads = ps->writes = ps->failures = 0;
    ps->last_err = 0;
    ops->read = rd;
    ops->write = wr;
    ops->ctx = ps;
}
