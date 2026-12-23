/* SPDX-License-Identifier: MIT */
/* M17Link settings record (m17l_settings.h). The firmware build compiles every file of m17link_apps/; this one is
   empty unless the image is FP2.1 (CONFIG_M17LINK_FP21, the codec) or a host test asks for all of it
   (M17L_SETTINGS_PROTOTYPE). build_profiles.sh checks that m17l_set_ symbols are in FP2.1 images and in no other */
#if defined(M17L_SETTINGS_PROTOTYPE) || (defined(CONFIG_M17LINK_FP21) && CONFIG_M17LINK_FP21)
#include "m17l_settings.h"

#include <string.h>

#include "m17l_msgr.h"                  /* m17l_crc32 */

#define HDR 6u
#define TRAILER 4u

void m17l_set_defaults(m17l_set_t *s)
{
    s->ask_receipt = true;
#if M17L_REL_POLICY
    s->attempts = 3;
#endif
    s->via = 0;
    s->layout = 0;
    s->auto_final = true;
    s->notices_quiet = false;
    s->receipt_wait_min = 2;
    s->home = 0;
    m17l_rcfg_defaults(&s->report);
    s->role = 0;
}

#define REPORT_LEN 22u

/* The first FP2.1 build wrote version 3 with one tag per reporting value, tags 8 to 18 in REPORT's own order and
   widths; af76282's version 3 is REPORT whole. Tag 8 is 6 bytes in the one and 22 in the other */
#define V3_SPLIT_FIRST 8u
#define V3_SPLIT_LAST 18u
static const uint8_t v3_split_len[] = { 6, 1, 1, 2, 2, 2, 2, 2, 1, 2, 1 };

/* The offset of a split tag's value in REPORT; its length in *n. False: not such a tag */
static bool v3_split(uint8_t tag, uint8_t *off, uint8_t *n)
{
    if (tag < V3_SPLIT_FIRST || tag > V3_SPLIT_LAST)
        return false;
    *off = 0;
    for (uint8_t t = V3_SPLIT_FIRST; t < tag; t++)
        *off = (uint8_t)(*off + v3_split_len[t - V3_SPLIT_FIRST]);
    *n = v3_split_len[tag - V3_SPLIT_FIRST];
    return true;
}

static uint8_t *put_le(uint8_t *p, uint64_t v, unsigned n)
{
    for (unsigned i = 0; i < n; i++)
        *p++ = (uint8_t)(v >> (8u * i));
    return p;
}

static uint64_t get_le(const uint8_t **p, unsigned n)
{
    uint64_t v = 0;
    for (unsigned i = 0; i < n; i++)
        v |= (uint64_t)(*p)[i] << (8u * i);
    *p += n;
    return v;
}

static void report_put(uint8_t *p, const m17l_rcfg_t *c)
{
    m17l_rcfg_t r = *c;
    r.sharing = M17L_SHARE_OFF;
    if (m17l_rcfg_check(&r) != M17L_RCFG_OK)
        m17l_rcfg_defaults(&r);
    p = put_le(p, r.gateway, 6);
    *p++ = r.loc_format;
    *p++ = r.mode;
    p = put_le(p, r.fixed_s, 2);
    p = put_le(p, r.stationary_s, 2);
    p = put_le(p, r.walking_s, 2);
    p = put_le(p, r.vehicle_s, 2);
    p = put_le(p, r.event_min_s, 2);
    *p++ = r.devtel ? 1 : 0;
    p = put_le(p, r.devtel_s, 2);
    *p = r.lowbat;
}

/* False (out as it was): a value the reporting policy would refuse */
static bool report_get(const uint8_t *p, m17l_rcfg_t *out)
{
    m17l_rcfg_t r;
    m17l_rcfg_defaults(&r);
    r.gateway = get_le(&p, 6);
    r.loc_format = *p++;
    r.mode = *p++;
    r.fixed_s = (uint16_t)get_le(&p, 2);
    r.stationary_s = (uint16_t)get_le(&p, 2);
    r.walking_s = (uint16_t)get_le(&p, 2);
    r.vehicle_s = (uint16_t)get_le(&p, 2);
    r.event_min_s = (uint16_t)get_le(&p, 2);
    uint8_t devtel = *p++;
    r.devtel = devtel == 1;
    r.devtel_s = (uint16_t)get_le(&p, 2);
    r.lowbat = *p;
    if (devtel > 1 || m17l_rcfg_check(&r) != M17L_RCFG_OK)
        return false;
    *out = r;
    return true;
}

static void put32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

static uint32_t get32(const uint8_t *p)
{
    return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

/* The valid range of each kept tag's one-byte value; false for a tag this code does not keep */
static bool range(uint8_t tag, uint8_t *lo, uint8_t *hi)
{
    switch (tag) {
    case M17L_SET_T_ASK: case M17L_SET_T_VIA: case M17L_SET_T_LAYOUT: case M17L_SET_T_FINALS:
    case M17L_SET_T_NOTICES: case M17L_SET_T_HOME:
        *lo = 0;
        *hi = tag == M17L_SET_T_HOME ? 5 : 1;
#if M17L_REL_POLICY
        if (tag == M17L_SET_T_ASK)
            *hi = 3;                        /* 1: up to 3 transmissions, 2: up to 2, 3: one. Other images read 2 and 3 as 1 */
#endif
        return true;
    case M17L_SET_T_ROLE:
        *lo = 0;
        *hi = 2;
        return true;
    case M17L_SET_T_RECEIPT_WAIT:
        *lo = 1;
        *hi = 30;
        return true;
    default:
        return false;
    }
}

static uint8_t value_of(const m17l_set_t *s, uint8_t tag)
{
    switch (tag) {
#if M17L_REL_POLICY
    case M17L_SET_T_ASK: return s->ask_receipt ? (uint8_t)(4u - (s->attempts != 0 ? s->attempts : 3u)) : 0;
#else
    case M17L_SET_T_ASK: return s->ask_receipt ? 1 : 0;
#endif
    case M17L_SET_T_VIA: return s->via;
    case M17L_SET_T_LAYOUT: return s->layout;
    case M17L_SET_T_FINALS: return s->auto_final ? 1 : 0;
    case M17L_SET_T_NOTICES: return s->notices_quiet ? 1 : 0;
    case M17L_SET_T_RECEIPT_WAIT: return s->receipt_wait_min;
    case M17L_SET_T_ROLE: return s->role;
    default: return s->home;
    }
}

static void set_value(m17l_set_t *s, uint8_t tag, uint8_t v)
{
    switch (tag) {
    case M17L_SET_T_ASK:
        s->ask_receipt = v != 0;
#if M17L_REL_POLICY
        s->attempts = v != 0 ? (uint8_t)(4u - v) : 3u;
#endif
        break;
    case M17L_SET_T_VIA: s->via = v; break;
    case M17L_SET_T_LAYOUT: s->layout = v; break;
    case M17L_SET_T_FINALS: s->auto_final = v != 0; break;
    case M17L_SET_T_NOTICES: s->notices_quiet = v != 0; break;
    case M17L_SET_T_RECEIPT_WAIT: s->receipt_wait_min = v; break;
    case M17L_SET_T_ROLE: s->role = v; break;
    default: s->home = v; break;
    }
}

size_t m17l_set_encode(const m17l_set_t *s, uint8_t ver, uint8_t *out, size_t cap)
{
    static const uint8_t tags[] = { M17L_SET_T_ASK, M17L_SET_T_VIA, M17L_SET_T_LAYOUT, M17L_SET_T_FINALS,
                                    M17L_SET_T_NOTICES, M17L_SET_T_RECEIPT_WAIT, M17L_SET_T_HOME,
                                    M17L_SET_T_ROLE };
    unsigned ntags = ver == 1 ? 5u : ver == 2 || ver == 3 ? 7u : ver == M17L_SET_VERSION ? 8u : 0u;
    size_t body = ntags * 3u + (ver >= 3 ? 2u + REPORT_LEN : 0u);
    size_t len = HDR + body + TRAILER;
    if (s == NULL || out == NULL || ntags == 0 || cap < len)
        return 0;
    m17l_set_t def;
    m17l_set_defaults(&def);
    put32(out, M17L_SET_MAGIC);
    out[4] = ver;
    out[5] = (uint8_t)body;
    uint8_t *p = out + HDR;
    for (unsigned i = 0; i < ntags; i++) {
        uint8_t lo = 0, hi = 0xFF, v = value_of(s, tags[i]);
        (void)range(tags[i], &lo, &hi);
        if (v < lo || v > hi)
            v = value_of(&def, tags[i]);
        *p++ = tags[i];
        *p++ = 1;
        *p++ = v;
    }
    if (ver >= 3) {
        *p++ = M17L_SET_T_REPORT;
        *p++ = REPORT_LEN;
        report_put(p, &s->report);
        p += REPORT_LEN;
    }
    put32(p, m17l_crc32(out, (size_t)(p - out)));
    return len;
}

m17l_set_report_t m17l_set_decode(const uint8_t *in, size_t len, m17l_set_t *s)
{
    m17l_set_report_t r = { M17L_SET_EMPTY, 0, 0, 0, 0 };
    m17l_set_defaults(s);
    if (in == NULL || len == 0)
        return r;
    r.result = M17L_SET_BAD;
    if (len < HDR + TRAILER || len > M17L_SET_MAX_BYTES || get32(in) != M17L_SET_MAGIC ||
        (size_t)in[5] + HDR + TRAILER != len || m17l_crc32(in, len - TRAILER) != get32(in + len - TRAILER))
        return r;
    r.version = in[4];
    if (r.version == 0)
        return r;
    /* First pass: the TLV must be well formed to the last byte, and each known tag one byte long. Nothing is taken
       from a record that fails, so a half-understood record never mixes with the defaults */
    const uint8_t *p = in + HDR, *end = in + len - TRAILER;
    while (p < end) {
        if (end - p < 2 || end - p - 2 < p[1])
            return r;
        uint8_t lo = 0, hi = 0, off, n;
        if (range(p[0], &lo, &hi) && p[1] != 1)
            return r;
        if (r.version == 3 && v3_split(p[0], &off, &n)) {
            if (p[1] != n && !(p[0] == M17L_SET_T_REPORT && p[1] == REPORT_LEN))
                return r;
        } else if (p[0] == M17L_SET_T_REPORT && p[1] != REPORT_LEN) {
            return r;
        }
        p += 2u + p[1];
    }
    m17l_set_t got;
    m17l_set_defaults(&got);
    uint8_t split[REPORT_LEN];          /* the reporting values of a split version 3 record, gathered */
    bool have_split = false;
    report_put(split, &got.report);
    for (p = in + HDR; p < end; p += 2u + p[1]) {
        uint8_t lo = 0, hi = 0;
        if (p[0] >= 0x80u) {
            r.ignored++;
            continue;
        }
        uint8_t off, n;
        if (r.version == 3 && p[1] != REPORT_LEN && v3_split(p[0], &off, &n)) {
            memcpy(split + off, p + 2, n);
            have_split = true;
            continue;
        }
        if (p[0] == M17L_SET_T_REPORT) {
            if (!report_get(p + 2, &got.report))
                r.clamped++;
            continue;
        }
        if (!range(p[0], &lo, &hi)) {
            r.unknown++;
            continue;
        }
        if (p[2] < lo || p[2] > hi) {
            r.clamped++;
            continue;
        }
        set_value(&got, p[0], p[2]);
    }
    if (have_split && !report_get(split, &got.report))
        r.clamped++;
    *s = got;
    r.result = r.version < M17L_SET_VERSION ? M17L_SET_MIGRATED : r.version > M17L_SET_VERSION ? M17L_SET_NEWER :
               M17L_SET_OK;
    return r;
}

#if defined(M17L_SETTINGS_PROTOTYPE)       /* the tests' RAM flash model, never in an image */
bool m17l_set_save(const m17l_flash_ops_t *f, const m17l_set_t *s)
{
    uint8_t buf[M17L_SET_MAX_BYTES];
    size_t n = m17l_set_encode(s, M17L_SET_VERSION, buf, sizeof buf);
    return n != 0 && m17l_store_save(f, buf, n);
}

m17l_set_report_t m17l_set_load(const m17l_flash_ops_t *f, m17l_set_t *s)
{
    uint8_t buf[M17L_SET_MAX_BYTES];
    size_t n = m17l_store_load(f, buf, sizeof buf);
    return m17l_set_decode(buf, n, s);
}
#endif
#else
typedef int m17l_settings_not_built_t;  /* ISO C wants a declaration in every file */
#endif
