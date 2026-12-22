/* SPDX-License-Identifier: MIT */
/* M17Link settings record (m17l_settings.h). The firmware build compiles every file of m17link_apps/; this one is
   empty unless the image is FP2.1 (CONFIG_M17LINK_FP21, the codec) or the unit test sets M17L_SETTINGS_PROTOTYPE (all
   of it). build_profiles.sh checks that m17l_set_ symbols are in FP2.1 images and in no other */
#if defined(M17L_SETTINGS_PROTOTYPE) || (defined(CONFIG_M17LINK_FP21) && CONFIG_M17LINK_FP21)
#include "m17l_settings.h"

#include <string.h>

#include "m17l_msgr.h"                  /* m17l_crc32 */

#define HDR 6u
#define TRAILER 4u

void m17l_set_defaults(m17l_set_t *s)
{
    s->ask_receipt = true;
    s->via = 0;
    s->layout = 0;
    s->auto_final = true;
    s->notices_quiet = false;
    s->receipt_wait_min = 2;
    s->home = 0;
    s->gateway = 0;
    s->loc_format = 0;
    s->mode = 2;
    s->fixed_s = 60;
    s->stationary_s = 300;
    s->walking_s = 60;
    s->vehicle_s = 30;
    s->event_min_s = 10;
    s->devtel = false;
    s->devtel_s = 300;
    s->lowbat = 1;
    s->role = 0;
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

/* Each kept tag: its field, its bytes on the wire, its valid range and the version that added it */
typedef struct {
    uint64_t hi;
    uint16_t lo, off;
    uint8_t tag, len, ver;
} field_t;

#define F(t, f, n, l, h, v) { (h), (l), (uint16_t)offsetof(m17l_set_t, f), (t), (n), (v) }
static const field_t fields[] = {
    F(M17L_SET_T_ASK, ask_receipt, 1, 0, 1, 1), F(M17L_SET_T_VIA, via, 1, 0, 1, 1),
    F(M17L_SET_T_LAYOUT, layout, 1, 0, 1, 1), F(M17L_SET_T_FINALS, auto_final, 1, 0, 1, 1),
    F(M17L_SET_T_NOTICES, notices_quiet, 1, 0, 1, 1), F(M17L_SET_T_RECEIPT_WAIT, receipt_wait_min, 1, 1, 30, 2),
    F(M17L_SET_T_HOME, home, 1, 0, 5, 2), F(M17L_SET_T_GATEWAY, gateway, 6, 0, 262143999999999ull, 3),
    F(M17L_SET_T_LOC_FORMAT, loc_format, 1, 0, 1, 3), F(M17L_SET_T_REPORT_MODE, mode, 1, 0, 2, 3),
    F(M17L_SET_T_FIXED_S, fixed_s, 2, 10, 3600, 3), F(M17L_SET_T_STATIONARY_S, stationary_s, 2, 60, 3600, 3),
    F(M17L_SET_T_WALKING_S, walking_s, 2, 10, 600, 3), F(M17L_SET_T_VEHICLE_S, vehicle_s, 2, 10, 600, 3),
    F(M17L_SET_T_EVENT_MIN_S, event_min_s, 2, 10, 120, 3), F(M17L_SET_T_DEVTEL, devtel, 1, 0, 1, 3),
    F(M17L_SET_T_DEVTEL_S, devtel_s, 2, 300, 3600, 3), F(M17L_SET_T_LOWBAT, lowbat, 1, 0, 1, 3),
    F(M17L_SET_T_ROLE, role, 1, 0, 2, 3),
};
#undef F
#define NFIELDS (sizeof fields / sizeof fields[0])

static const field_t *field_of(uint8_t tag)
{
    for (unsigned i = 0; i < NFIELDS; i++)
        if (fields[i].tag == tag)
            return &fields[i];
    return NULL;
}

/* The field in the struct: a bool or u8, a u16, or (6 bytes on the wire) a u64 */
static uint64_t value_of(const m17l_set_t *s, const field_t *f)
{
    const uint8_t *p = (const uint8_t *)s + f->off;
    if (f->len == 1)
        return *p;
    if (f->len == 2) {
        uint16_t v;
        memcpy(&v, p, sizeof v);
        return v;
    }
    uint64_t v;
    memcpy(&v, p, sizeof v);
    return v;
}

static void set_value(m17l_set_t *s, const field_t *f, uint64_t v)
{
    uint8_t *p = (uint8_t *)s + f->off;
    if (f->len == 1) {
        *p = (uint8_t)v;
    } else if (f->len == 2) {
        uint16_t w = (uint16_t)v;
        memcpy(p, &w, sizeof w);
    } else {
        memcpy(p, &v, sizeof v);
    }
}

size_t m17l_set_encode(const m17l_set_t *s, uint8_t ver, uint8_t *out, size_t cap)
{
    if (s == NULL || out == NULL || ver == 0 || ver > M17L_SET_VERSION)
        return 0;
    size_t body = 0;
    for (unsigned i = 0; i < NFIELDS; i++)
        if (fields[i].ver <= ver)
            body += 2u + fields[i].len;
    size_t len = HDR + body + TRAILER;
    if (cap < len)
        return 0;
    m17l_set_t def;
    m17l_set_defaults(&def);
    put32(out, M17L_SET_MAGIC);
    out[4] = ver;
    out[5] = (uint8_t)body;
    uint8_t *p = out + HDR;
    for (unsigned i = 0; i < NFIELDS; i++) {
        const field_t *f = &fields[i];
        if (f->ver > ver)
            continue;
        uint64_t v = value_of(s, f);
        if (v < f->lo || v > f->hi)
            v = value_of(&def, f);
        *p++ = f->tag;
        *p++ = f->len;
        for (uint8_t k = 0; k < f->len; k++)
            *p++ = (uint8_t)(v >> (8u * k));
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
    /* First pass: the TLV must be well formed to the last byte, and each known tag its own length. Nothing is taken
       from a record that fails, so a half-understood record never mixes with the defaults */
    const uint8_t *p = in + HDR, *end = in + len - TRAILER;
    while (p < end) {
        if (end - p < 2 || end - p - 2 < p[1])
            return r;
        const field_t *f = field_of(p[0]);
        if (f != NULL && p[1] != f->len)
            return r;
        p += 2u + p[1];
    }
    m17l_set_t got;
    m17l_set_defaults(&got);
    for (p = in + HDR; p < end; p += 2u + p[1]) {
        if (p[0] >= 0x80u) {
            r.ignored++;
            continue;
        }
        const field_t *f = field_of(p[0]);
        if (f == NULL) {
            r.unknown++;
            continue;
        }
        uint64_t v = 0;
        for (uint8_t k = 0; k < f->len; k++)
            v |= (uint64_t)p[2u + k] << (8u * k);
        if (v < f->lo || v > f->hi) {
            r.clamped++;
            continue;
        }
        set_value(&got, f, v);
    }
    *s = got;
    r.result = r.version < M17L_SET_VERSION ? M17L_SET_MIGRATED : r.version > M17L_SET_VERSION ? M17L_SET_NEWER :
               M17L_SET_OK;
    return r;
}

#if defined(M17L_SETTINGS_PROTOTYPE)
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
