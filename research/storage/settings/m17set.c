/* SPDX-License-Identifier: MIT */
/* M17Link persistent settings: HOST-ONLY PROTOTYPE. See m17set.h. */
#include "m17set.h"

#include <string.h>

/* CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF): over bytes 0-5 and 8-15 (the CRC field itself is excluded) */
static uint16_t crc16(const uint8_t *p, size_t n, uint16_t c)
{
    while (n--) {
        c = (uint16_t)(c ^ ((uint16_t)*p++ << 8));
        for (int i = 0; i < 8; i++) c = (uint16_t)((c & 0x8000u) ? (uint16_t)((c << 1) ^ 0x1021u) : (uint16_t)(c << 1));
    }
    return c;
}

static uint16_t rec_crc(const uint8_t *r)
{
    return crc16(r + 8, M17SET_REC_LEN - 8, crc16(r, 6, 0xFFFFu));
}

void m17set_defaults(m17set_values_t *v, uint8_t boot_sound_default)
{
    v->device_role = M17SET_ROLE_HANDHELD;
    v->display_flags = 0;
    v->gps_report_mode = M17SET_GPS_OFF;          /* location sharing is never on by default */
    v->boot_sound = boot_sound_default ? 1u : 0u;
    v->gw_monitor = 1;
}

bool m17set_decode(const uint8_t *in, size_t len, const m17set_values_t *d, m17set_values_t *out, unsigned *fixed, bool *newer)
{
    unsigned fx = 0;
    bool nw = false;
    *out = *d;
    if (len < M17SET_REC_LEN || in[0] == 0) goto bad;
    if (in[0] > M17SET_REC_VERSION) { nw = true; goto bad; }     /* a newer record: unknown layout, left alone */
    if (rec_crc(in) != (uint16_t)(in[6] | (in[7] << 8))) goto bad;
    /* a longer version-1 record (later, appended fields) is read as version 1 */
    if (in[1] < M17SET_ROLE_COUNT) out->device_role = in[1]; else fx++;
    if ((in[2] & ~M17SET_DISPLAY_MASK) == 0) out->display_flags = in[2]; else fx++;
    if (in[3] < M17SET_GPS_COUNT) out->gps_report_mode = in[3]; else fx++;
    if (in[4] <= 1) out->boot_sound = in[4]; else fx++;
    if (in[5] <= 1) out->gw_monitor = in[5]; else fx++;
    if (fixed) *fixed = fx;
    if (newer) *newer = false;
    return true;
bad:
    if (fixed) *fixed = 0;
    if (newer) *newer = nw;
    return false;
}

size_t m17set_encode(const m17set_values_t *v, const uint8_t *prev, size_t prev_len, uint8_t *out)
{
    size_t n = M17SET_REC_LEN;
    memset(out, 0, M17SET_REC_LEN);              /* out holds the result: 16 bytes, or prev_len (up to M17SET_RAW_MAX) */
    if (prev != NULL && prev_len >= M17SET_REC_LEN && prev[0] == M17SET_REC_VERSION) {
        n = prev_len < M17SET_RAW_MAX ? prev_len : M17SET_RAW_MAX;
        memcpy(out, prev, n);                    /* reserved bytes and an appended tail stay as found */
    }
    out[0] = M17SET_REC_VERSION;
    out[1] = v->device_role;
    out[2] = v->display_flags;
    out[3] = v->gps_report_mode;
    out[4] = v->boot_sound;
    out[5] = v->gw_monitor;
    uint16_t c = rec_crc(out);
    out[6] = (uint8_t)c;
    out[7] = (uint8_t)(c >> 8);
    return n;
}

void m17set_init(m17set_t *s, m17set_kv_t kv, uint16_t key, uint8_t boot_sound_default)
{
    memset(s, 0, sizeof *s);
    s->kv = kv;
    s->key = key;
    m17set_defaults(&s->defaults, boot_sound_default);
    s->v = s->defaults;
    s->loaded = M17SET_LOAD_ABSENT;
}

m17set_load_t m17set_load(m17set_t *s)
{
    uint8_t buf[M17SET_RAW_MAX + 8];
    size_t len = 0;
    s->v = s->defaults;
    s->raw_len = 0;
    s->dirty = false;
    s->gps_auto_confirmed = false;
    int r = s->kv.get(s->kv.ctx, s->key, buf, sizeof buf, &len);
    if (r == M17SET_KV_UNUSABLE || r == M17SET_KV_IOERR) return s->loaded = M17SET_LOAD_STORE_UNUSABLE;
    if (r == M17SET_KV_ABSENT) return s->loaded = M17SET_LOAD_ABSENT;
    unsigned fixed = 0;
    bool newer = false;
    if (!m17set_decode(buf, len < sizeof buf ? len : sizeof buf, &s->defaults, &s->v, &fixed, &newer))
        return s->loaded = newer ? M17SET_LOAD_NEWER : M17SET_LOAD_BAD;
    s->raw_len = len < M17SET_RAW_MAX ? len : M17SET_RAW_MAX;
    memcpy(s->raw, buf, s->raw_len);
    return s->loaded = fixed ? M17SET_LOAD_DEFAULTED_FIELDS : M17SET_LOAD_OK;
}

static bool blocked(const m17set_t *s)
{
    return s->loaded == M17SET_LOAD_NEWER || s->loaded == M17SET_LOAD_STORE_UNUSABLE;
}

m17set_chg_t m17set_change(m17set_t *s, m17set_field_t f, uint8_t value, bool confirmed, uint32_t now_ms)
{
    uint8_t *dst;
    switch (f) {
    case M17SET_F_ROLE: if (value >= M17SET_ROLE_COUNT) return M17SET_CHG_BAD_VALUE; dst = &s->v.device_role; break;
    case M17SET_F_DISPLAY: if (value & ~M17SET_DISPLAY_MASK) return M17SET_CHG_BAD_VALUE; dst = &s->v.display_flags; break;
    case M17SET_F_GPS: if (value >= M17SET_GPS_COUNT) return M17SET_CHG_BAD_VALUE; dst = &s->v.gps_report_mode; break;
    case M17SET_F_BOOT: if (value > 1) return M17SET_CHG_BAD_VALUE; dst = &s->v.boot_sound; break;
    case M17SET_F_GWMON: if (value > 1) return M17SET_CHG_BAD_VALUE; dst = &s->v.gw_monitor; break;
    default: return M17SET_CHG_BAD_VALUE;
    }
    if (!confirmed) return M17SET_CHG_NEEDS_CONFIRM;           /* a host, a timer or a restored value never confirms */
    if (blocked(s)) return M17SET_CHG_BLOCKED;
    if (*dst == value && !(f == M17SET_F_GPS && value == M17SET_GPS_AUTO && !s->gps_auto_confirmed)) return M17SET_CHG_UNCHANGED;
    *dst = value;
    if (f == M17SET_F_GPS) s->gps_auto_confirmed = (value == M17SET_GPS_AUTO);   /* the operator just chose it */
    s->dirty = true;
    s->dirty_at = now_ms;
    return M17SET_CHG_PENDING;
}

bool m17set_flush(m17set_t *s, uint32_t now_ms)
{
    uint8_t rec[M17SET_RAW_MAX];
    if (!s->dirty || blocked(s)) return false;
    if ((uint32_t)(now_ms - s->dirty_at) < M17SET_DEBOUNCE_MS) return false;
    if (s->retry_at != 0 && (int32_t)(now_ms - s->retry_at) < 0) return false;
    size_t n = m17set_encode(&s->v, s->loaded == M17SET_LOAD_BAD ? NULL : s->raw, s->raw_len, rec);
    if (s->raw_len == n && memcmp(rec, s->raw, n) == 0) {      /* back to what is stored: no write, no wear */
        s->dirty = false;
        s->skipped_writes++;
        return false;
    }
    if (s->kv.set(s->kv.ctx, s->key, rec, n) != M17SET_KV_OK) {
        s->failed_writes++;
        s->retry_at = now_ms + M17SET_RETRY_MS;
        if (s->retry_at == 0) s->retry_at = 1;
        return false;                                           /* stays dirty; the value in force is unchanged */
    }
    memcpy(s->raw, rec, n);
    s->raw_len = n;
    s->loaded = M17SET_LOAD_OK;
    s->dirty = false;
    s->retry_at = 0;
    s->writes++;
    return true;
}

m17set_chg_t m17set_reset(m17set_t *s, bool confirmed, uint32_t now_ms)
{
    if (!confirmed) return M17SET_CHG_NEEDS_CONFIRM;
    if (s->loaded == M17SET_LOAD_STORE_UNUSABLE) return M17SET_CHG_BLOCKED;      /* the area itself is not ours to write */
    s->v = s->defaults;
    s->raw_len = 0;
    s->loaded = M17SET_LOAD_BAD;               /* a fresh record replaces whatever was there */
    s->gps_auto_confirmed = false;
    s->dirty = true;
    s->dirty_at = now_ms;
    return M17SET_CHG_PENDING;
}

uint8_t m17set_effective_gps(const m17set_t *s)
{
    if (s->v.gps_report_mode == M17SET_GPS_AUTO && !s->gps_auto_confirmed) return M17SET_GPS_MANUAL;
    return s->v.gps_report_mode;
}

void m17set_confirm_gps_auto(m17set_t *s, bool confirmed)
{
    if (confirmed && s->v.gps_report_mode == M17SET_GPS_AUTO) s->gps_auto_confirmed = true;
}
