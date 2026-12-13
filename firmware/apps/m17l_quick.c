/* SPDX-License-Identifier: MIT */
/* M17Link quick replies: compact record codec (m17l_quick.h) */
#include "m17l_quick.h"

#include <string.h>

uint16_t m17l_quick_crc16(const uint8_t *p, size_t n)
{
    uint16_t crc = 0xFFFFu;
    for (size_t i = 0; i < n; i++) {
        crc ^= (uint16_t)((uint16_t)p[i] << 8);
        for (unsigned b = 0; b < 8; b++)
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1);
    }
    return crc;
}

size_t m17l_quick_encode(const m17l_msgr_t *m, uint8_t *out, size_t cap)
{
    size_t at = M17L_QUICK_HDR;
    uint8_t count = 0;

    if (cap < M17L_QUICK_HDR + 2u)
        return 0;
    for (unsigned i = 0; i < M17L_MSGR_QUICK; i++) {
        size_t n = strlen(m->quick[i]);
        if (n == 0 || m->quick_id[i] == 0)
            continue;
        if (at + 2u + n + 2u > cap)
            return 0;
        out[at++] = m->quick_id[i];
        out[at++] = (uint8_t)n;
        memcpy(out + at, m->quick[i], n);
        at += n;
        count++;
    }
    out[0] = 'Q';
    out[1] = 'R';
    out[2] = M17L_QUICK_VERSION;
    out[3] = count;
    out[4] = (uint8_t)M17L_MSGR_QUICK_LEN;
    out[5] = (uint8_t)M17L_MSGR_QUICK;
    uint16_t crc = m17l_quick_crc16(out, at);
    out[at++] = (uint8_t)(crc >> 8);
    out[at++] = (uint8_t)crc;
    return at;
}

m17l_quick_status_t m17l_quick_check(const uint8_t *rec, size_t len)
{
    if (rec == NULL || len < M17L_QUICK_HDR + 2u || rec[0] != 'Q' || rec[1] != 'R')
        return M17L_QUICK_E_FORMAT;
    if (m17l_quick_crc16(rec, len - 2u) != (uint16_t)((rec[len - 2u] << 8) | rec[len - 1u]))
        return M17L_QUICK_E_CRC;
    if (rec[2] != M17L_QUICK_VERSION)
        return M17L_QUICK_E_VERSION;
    unsigned count = rec[3];
    size_t at = M17L_QUICK_HDR, end = len - 2u;
    uint8_t seen[(M17L_QUICK_ID_MAX + 8u) / 8u];

    memset(seen, 0, sizeof seen);
    for (unsigned k = 0; k < count; k++) {
        if (at + 2u > end)
            return M17L_QUICK_E_FORMAT;
        uint8_t id = rec[at], n = rec[at + 1u];
        at += 2u;
        if (n > end - at)
            return M17L_QUICK_E_FORMAT;
        if (k >= M17L_MSGR_QUICK)
            return M17L_QUICK_E_COUNT;
        if (id == 0 || id > M17L_QUICK_ID_MAX)
            return M17L_QUICK_E_ID;
        if (seen[id / 8u] & (1u << (id % 8u)))
            return M17L_QUICK_E_DUP_ID;
        seen[id / 8u] |= (uint8_t)(1u << (id % 8u));
        if (n > M17L_MSGR_QUICK_LEN)
            return M17L_QUICK_E_LONG;
        if (!m17l_quick_text_ok((const char *)rec + at, n, M17L_MSGR_QUICK_LEN))
            return M17L_QUICK_E_TEXT;
        at += n;
    }
    return at == end ? M17L_QUICK_OK : M17L_QUICK_E_FORMAT;
}

m17l_quick_status_t m17l_quick_apply(m17l_msgr_t *m, const uint8_t *rec, size_t len)
{
    m17l_quick_status_t s = m17l_quick_check(rec, len);
    if (s != M17L_QUICK_OK)
        return s;
    size_t at = M17L_QUICK_HDR;
    memset(m->quick, 0, sizeof m->quick);
    memset(m->quick_id, 0, sizeof m->quick_id);
    for (unsigned k = 0; k < rec[3]; k++) {
        uint8_t n = rec[at + 1u];
        m->quick_id[k] = rec[at];
        memcpy(m->quick[k], rec + at + 2u, n);
        m->quick[k][n] = '\0';
        at += 2u + n;
    }
    m->quick_gen++;
    return M17L_QUICK_OK;
}

const char *m17l_quick_status_name(m17l_quick_status_t s)
{
    static const char *const names[] = { "ok", "format", "crc", "version", "count", "long", "text", "id", "dup_id" };
    return (unsigned)s < sizeof names / sizeof names[0] ? names[s] : "?";
}
