/* SPDX-License-Identifier: MIT */
/* Persistent settings prototype (research/storage/settings): HOST + SIMULATION. No physical flash. */
#include "t_common.h"
#include "m17set.h"
#include "rfkv_sim.h"

_Static_assert(sizeof(m17set_values_t) == 5, "only five preferences are persisted: no TX authorization, session or counter");

#define KEY M17SET_KEY_PLACEHOLDER
static rfkv_sim_t F;

static void fresh(m17set_t *s, uint32_t seed)
{
    memset(&F, 0, sizeof F);
    F.seed = seed;
    rfkv_sim_init(&F);
    m17set_init(s, rfkv_sim_kv(&F), KEY, 1);
}

static void other_owners(void)                    /* RadioFoundry's own keys, and one from a future firmware */
{
    static const uint8_t a[] = { 1, 2, 3 }, b[] = { 0xAA, 0xBB, 0xCC, 0xDD, 0xEE }, c[] = { 'f', 'u', 't', 'u', 'r', 'e' };
    CHECK_EQ(rfkv_sim_put(&F, 0x0100, a, sizeof a), M17SET_KV_OK);
    CHECK_EQ(rfkv_sim_put(&F, 0x0201, b, sizeof b), M17SET_KV_OK);
    CHECK_EQ(rfkv_sim_put(&F, 0x7001, c, sizeof c), M17SET_KV_OK);
}

static void snapshot_others(uint8_t snap[3][8], size_t lens[3])
{
    static const uint16_t keys[3] = { 0x0100, 0x0201, 0x7001 };
    for (int i = 0; i < 3; i++) { memset(snap[i], 0, 8); CHECK_EQ(rfkv_sim_get(&F, keys[i], snap[i], 8, &lens[i]), M17SET_KV_OK); }
}
static int others_intact(const uint8_t snap[3][8], const size_t lens[3])
{
    static const uint16_t keys[3] = { 0x0100, 0x0201, 0x7001 };
    for (int i = 0; i < 3; i++) {
        uint8_t b[8]; size_t l = 0;
        if (rfkv_sim_get(&F, keys[i], b, 8, &l) != M17SET_KV_OK || l != lens[i] || memcmp(b, snap[i], l) != 0) return 0;
    }
    return 1;
}

static void test_codec(void)
{
    m17set_values_t d, v, o;
    unsigned fixed; bool newer;
    uint8_t rec[M17SET_RAW_MAX];
    m17set_defaults(&d, 1);
    CHECK(d.device_role == M17SET_ROLE_HANDHELD && d.gps_report_mode == M17SET_GPS_OFF && d.boot_sound == 1 && d.gw_monitor == 1);
    v = (m17set_values_t){ M17SET_ROLE_GATEWAY, 3, M17SET_GPS_MANUAL, 0, 0 };
    CHECK_EQ(m17set_encode(&v, NULL, 0, rec), 16);
    /* golden vector shared with QA: version 1, role 1, display 3, gps 1, boot 0, monitor 0, crc16, reserved zeros */
    static const uint8_t GOLD[16] = { 0x01, 0x01, 0x03, 0x01, 0x00, 0x00, 0xbe, 0x4a, 0, 0, 0, 0, 0, 0, 0, 0 };   /* crc16 0x4abe, little endian */
    CHECK(memcmp(rec, GOLD, 16) == 0);
    CHECK(m17set_decode(rec, 16, &d, &o, &fixed, &newer) && fixed == 0 && o.device_role == 1 && o.display_flags == 3 &&
          o.gps_report_mode == 1 && o.boot_sound == 0 && o.gw_monitor == 0);
    printf("golden settings record: ");
    for (int i = 0; i < 16; i++) printf("%02x", rec[i]);
    printf("\n");
    /* integrity failures ignore the whole record */
    uint8_t bad[16]; memcpy(bad, rec, 16);
    bad[2] ^= 1; CHECK(!m17set_decode(bad, 16, &d, &o, &fixed, &newer) && !newer && o.device_role == d.device_role);
    CHECK(!m17set_decode(rec, 15, &d, &o, &fixed, &newer));                       /* short */
    memcpy(bad, rec, 16); bad[0] = 0; CHECK(!m17set_decode(bad, 16, &d, &o, &fixed, &newer) && !newer);   /* version 0 never existed */
    memcpy(bad, rec, 16); bad[0] = 2; CHECK(!m17set_decode(bad, 16, &d, &o, &fixed, &newer) && newer);    /* newer: ignored, flagged */
    /* an out-of-range field falls back alone: the record is otherwise valid (CRC recomputed over the bad value) */
    memcpy(bad, rec, 16); bad[1] = 9; bad[3] = 7;
    { m17set_values_t t = v; uint8_t tmp[M17SET_RAW_MAX]; m17set_encode(&t, NULL, 0, tmp); memcpy(bad, tmp, 16); bad[1] = 9; bad[3] = 7;
      /* recompute the crc through encode of a doctored value set is not possible: patch via the module's own crc */
      m17set_values_t z = v; z.device_role = 9; z.gps_report_mode = 7; m17set_encode(&z, NULL, 0, bad); }
    CHECK(m17set_decode(bad, 16, &d, &o, &fixed, &newer) && fixed == 2 && o.device_role == M17SET_ROLE_HANDHELD &&
          o.gps_report_mode == M17SET_GPS_OFF && o.display_flags == 3 && o.boot_sound == 0);
    /* forward compatible: a longer version-1 record is read as version 1; reserved bytes and the tail survive a rewrite */
    uint8_t grown[24]; memcpy(grown, rec, 16);
    for (int i = 8; i < 16; i++) grown[i] = (uint8_t)(0xA0 + i);          /* a later firmware used the reserved bytes */
    for (int i = 16; i < 24; i++) grown[i] = (uint8_t)(0xB0 + i);
    uint8_t g2[M17SET_RAW_MAX]; m17set_encode(&v, grown, 24, g2);          /* recompute the crc over the new reserved bytes */
    memcpy(grown, g2, 24); /* encode kept prev bytes 8..23 */
    CHECK(m17set_decode(grown, 24, &d, &o, &fixed, &newer) && o.device_role == 1);
    m17set_values_t v2 = v; v2.boot_sound = 1;
    CHECK_EQ(m17set_encode(&v2, grown, 24, g2), 24);
    CHECK(memcmp(g2 + 8, grown + 8, 16) == 0 && g2[4] == 1);               /* reserved + tail as found */
}

static void test_load_and_no_writes(void)
{
    m17set_t s;
    fresh(&s, 1);
    long ops0 = F.ops;
    CHECK_EQ(m17set_load(&s), M17SET_LOAD_ABSENT);
    CHECK(s.v.device_role == 0 && s.v.gps_report_mode == 0 && m17set_effective_gps(&s) == M17SET_GPS_OFF);
    CHECK_EQ(F.ops, ops0);                                                      /* loading never writes */
    CHECK_EQ(m17set_flush(&s, 100000), 0);
    CHECK_EQ(F.ops, ops0);                                                      /* nothing dirty: no write */
    /* unconfirmed changes (a host, a timer, a restored value) are refused */
    CHECK_EQ(m17set_change(&s, M17SET_F_ROLE, M17SET_ROLE_GATEWAY, false, 0), M17SET_CHG_NEEDS_CONFIRM);
    CHECK_EQ(m17set_change(&s, M17SET_F_ROLE, 9, true, 0), M17SET_CHG_BAD_VALUE);
    CHECK_EQ(m17set_change(&s, M17SET_F_DISPLAY, 0x80, true, 0), M17SET_CHG_BAD_VALUE);
    CHECK_EQ(m17set_change(&s, M17SET_F_BOOT, 1, true, 0), M17SET_CHG_UNCHANGED);    /* already the default */
    CHECK(!s.dirty && s.v.device_role == 0);
    /* a confirmed change waits for the debounce, then one write */
    CHECK_EQ(m17set_change(&s, M17SET_F_ROLE, M17SET_ROLE_GATEWAY, true, 1000), M17SET_CHG_PENDING);
    CHECK_EQ(m17set_flush(&s, 1000 + M17SET_DEBOUNCE_MS - 1), 0);
    CHECK_EQ(F.ops, ops0);
    CHECK_EQ(m17set_flush(&s, 1000 + M17SET_DEBOUNCE_MS), 1);
    CHECK_EQ(s.writes, 1);
    CHECK_EQ(F.erases, 3);                                                      /* J1, journal header, target: as storage.c */
    printf("one settings write: %u erases, %u page programs, flash lock held up to %u ms worst case (planning figures)\n",
           F.erases, F.pages, F.busy_ms_max);
    /* same value again, and a change that is reverted before the debounce: no write */
    long ops1 = F.ops;
    CHECK_EQ(m17set_change(&s, M17SET_F_ROLE, M17SET_ROLE_GATEWAY, true, 9000), M17SET_CHG_UNCHANGED);
    CHECK_EQ(m17set_change(&s, M17SET_F_GWMON, 0, true, 9000), M17SET_CHG_PENDING);
    CHECK_EQ(m17set_change(&s, M17SET_F_GWMON, 1, true, 9500), M17SET_CHG_PENDING);
    CHECK_EQ(m17set_flush(&s, 20000), 0);
    CHECK_EQ(s.skipped_writes, 1);
    CHECK_EQ(F.ops, ops1);                                                      /* back to the stored record: no wear */
    /* many identical flushes never write */
    for (int i = 0; i < 100; i++) m17set_flush(&s, 30000u + (uint32_t)i);
    CHECK_EQ(F.ops, ops1);
    /* read back after a restart */
    m17set_t r; m17set_init(&r, rfkv_sim_kv(&F), KEY, 1);
    CHECK_EQ(m17set_load(&r), M17SET_LOAD_OK);
    CHECK(r.v.device_role == M17SET_ROLE_GATEWAY && r.v.gw_monitor == 1);
}

static void test_states(void)
{
    m17set_t s; uint8_t rec[M17SET_RAW_MAX];
    /* corrupted record: defaults, and the next CONFIRMED change writes a fresh valid record */
    fresh(&s, 2);
    m17set_values_t v = { 2, 1, 1, 1, 1 };
    m17set_encode(&v, NULL, 0, rec); rec[3] ^= 0x10;                              /* the CRC no longer matches */
    CHECK_EQ(rfkv_sim_put(&F, KEY, rec, 16), M17SET_KV_OK);
    CHECK_EQ(m17set_load(&s), M17SET_LOAD_BAD);
    CHECK(s.v.device_role == 0 && s.v.gps_report_mode == 0);
    CHECK_EQ(m17set_change(&s, M17SET_F_DISPLAY, 1, true, 0), M17SET_CHG_PENDING);
    CHECK_EQ(m17set_flush(&s, 5000), 1);
    m17set_t r; m17set_init(&r, rfkv_sim_kv(&F), KEY, 1);
    CHECK_EQ(m17set_load(&r), M17SET_LOAD_OK);
    CHECK(r.v.display_flags == 1 && r.v.device_role == 0);
    /* out-of-range field: that field defaults, the rest is used */
    fresh(&s, 3);
    { m17set_values_t z = { 7, 2, 1, 0, 0 }; m17set_encode(&z, NULL, 0, rec); }
    CHECK_EQ(rfkv_sim_put(&F, KEY, rec, 16), M17SET_KV_OK);
    CHECK_EQ(m17set_load(&s), M17SET_LOAD_DEFAULTED_FIELDS);
    CHECK(s.v.device_role == 0 && s.v.display_flags == 2 && s.v.gps_report_mode == 1 && s.v.boot_sound == 0);
    /* a newer record: defaults, nothing written over it, even by a confirmed change; only an explicit reset replaces it */
    fresh(&s, 4);
    { m17set_values_t z = { 1, 0, 1, 1, 1 }; m17set_encode(&z, NULL, 0, rec); rec[0] = 2; }
    CHECK_EQ(rfkv_sim_put(&F, KEY, rec, 16), M17SET_KV_OK);
    long ops0 = F.ops;
    CHECK_EQ(m17set_load(&s), M17SET_LOAD_NEWER);
    CHECK(s.v.device_role == 0);
    CHECK_EQ(m17set_change(&s, M17SET_F_ROLE, 1, true, 0), M17SET_CHG_BLOCKED);
    CHECK_EQ(m17set_flush(&s, 99999), 0);
    CHECK_EQ(F.ops, ops0);
    uint8_t back[16]; size_t n = 0;
    CHECK(rfkv_sim_get(&F, KEY, back, sizeof back, &n) == M17SET_KV_OK && n == 16 && back[0] == 2);   /* the newer record is intact */
    CHECK_EQ(m17set_reset(&s, false, 0), M17SET_CHG_NEEDS_CONFIRM);
    CHECK_EQ(m17set_reset(&s, true, 1000), M17SET_CHG_PENDING);
    CHECK_EQ(m17set_flush(&s, 1000 + M17SET_DEBOUNCE_MS), 1);
    CHECK(rfkv_sim_get(&F, KEY, back, sizeof back, &n) == M17SET_KV_OK && back[0] == 1);
    /* a foreign, damaged or newer RFKV area is never written, whatever is asked */
    fresh(&s, 5);
    F.newer_version = 1;
    CHECK_EQ(m17set_load(&s), M17SET_LOAD_STORE_UNUSABLE);
    CHECK_EQ(m17set_change(&s, M17SET_F_ROLE, 1, true, 0), M17SET_CHG_BLOCKED);
    CHECK_EQ(m17set_reset(&s, true, 0), M17SET_CHG_BLOCKED);
    memset(F.main, 0x5A, 64); F.newer_version = 0;                                   /* damaged area */
    CHECK_EQ(m17set_load(&s), M17SET_LOAD_STORE_UNUSABLE);
    /* a failed write keeps the value in force, stays dirty, and retries only after the delay */
    fresh(&s, 6);
    m17set_load(&s);
    CHECK_EQ(m17set_change(&s, M17SET_F_GWMON, 0, true, 0), M17SET_CHG_PENDING);
    F.cut_at = F.ops + 2; /* power fails in the first erase sequence */
    CHECK_EQ(m17set_flush(&s, 5000), 0);
    CHECK_EQ(s.failed_writes, 1);
    CHECK(s.dirty && s.v.gw_monitor == 0);
    rfkv_sim_power_on(&F);
    CHECK_EQ(m17set_flush(&s, 5000 + M17SET_RETRY_MS - 1), 0);
    CHECK_EQ(m17set_flush(&s, 5000 + M17SET_RETRY_MS), 1);
}

static void test_gps_never_auto(void)
{
    m17set_t s, r; uint8_t rec[M17SET_RAW_MAX];
    fresh(&s, 7);
    m17set_load(&s);
    CHECK_EQ(m17set_change(&s, M17SET_F_GPS, M17SET_GPS_AUTO, true, 0), M17SET_CHG_PENDING);
    CHECK_EQ(m17set_effective_gps(&s), M17SET_GPS_AUTO);          /* the operator chose it just now, in this power-up */
    CHECK_EQ(m17set_flush(&s, 3000), 1);
    m17set_init(&r, rfkv_sim_kv(&F), KEY, 1);                     /* restart */
    CHECK_EQ(m17set_load(&r), M17SET_LOAD_OK);
    CHECK_EQ(r.v.gps_report_mode, M17SET_GPS_AUTO);                /* the preference is kept ... */
    CHECK_EQ(m17set_effective_gps(&r), M17SET_GPS_MANUAL);         /* ... but nothing is shared automatically */
    m17set_confirm_gps_auto(&r, false);
    CHECK_EQ(m17set_effective_gps(&r), M17SET_GPS_MANUAL);
    m17set_confirm_gps_auto(&r, true);                             /* the operator confirms in this power-up */
    CHECK_EQ(m17set_effective_gps(&r), M17SET_GPS_AUTO);
    /* an old record with automatic, found by a fresh radio state: same rule */
    { m17set_values_t z = { 0, 0, M17SET_GPS_AUTO, 1, 1 }; m17set_encode(&z, NULL, 0, rec); }
    fresh(&s, 8);
    rfkv_sim_put(&F, KEY, rec, 16);
    m17set_load(&s);
    CHECK_EQ(m17set_effective_gps(&s), M17SET_GPS_MANUAL);
    /* re-selecting automatic that is already the stored value still needs the operator's confirmation to take effect */
    CHECK_EQ(m17set_change(&s, M17SET_F_GPS, M17SET_GPS_AUTO, true, 0), M17SET_CHG_PENDING);
    CHECK_EQ(m17set_effective_gps(&s), M17SET_GPS_AUTO);
    CHECK_EQ(m17set_change(&s, M17SET_F_GPS, M17SET_GPS_AUTO, false, 0), M17SET_CHG_NEEDS_CONFIRM);
    /* a role is a label: loading GATEWAY grants nothing (the struct holds no authorization at all) */
    { m17set_values_t z = { M17SET_ROLE_GATEWAY, 0, 0, 1, 1 }; m17set_encode(&z, NULL, 0, rec); }
    fresh(&s, 9); rfkv_sim_put(&F, KEY, rec, 16); m17set_load(&s);
    CHECK_EQ(s.v.device_role, M17SET_ROLE_GATEWAY);
}

/* power loss at every flash operation of a settings write: old record or new, never neither, other owners untouched */
static void test_power_loss_sweep(void)
{
    uint8_t snap[3][8]; size_t lens[3];
    long total = 0;
    int old_seen = 0, new_seen = 0, cases = 0;
    for (long cut = 1; cut < 400; cut++) {
        m17set_t s;
        fresh(&s, 100u + (uint32_t)cut);
        other_owners();
        m17set_load(&s);
        m17set_change(&s, M17SET_F_ROLE, M17SET_ROLE_GATEWAY, true, 0);
        m17set_flush(&s, 3000);                                       /* the old state: GATEWAY label stored */
        snapshot_others(snap, lens);
        m17set_change(&s, M17SET_F_DISPLAY, 3, true, 10000);          /* the change under test */
        long base = F.ops;
        F.cut_at = base + cut;
        m17set_flush(&s, 13000);
        bool cutnow = F.cut;
        if (!cutnow) { total = base + cut - 1 - base; (void)total; F.cut_at = -1; }
        rfkv_sim_power_on(&F);
        CHECK(rfkv_sim_valid(&F));
        CHECK(others_intact(snap, lens));
        m17set_t r; m17set_init(&r, rfkv_sim_kv(&F), KEY, 1);
        m17set_load_t lt = m17set_load(&r);
        CHECK(lt == M17SET_LOAD_OK);
        CHECK(r.v.device_role == M17SET_ROLE_GATEWAY);
        CHECK(r.v.display_flags == 0 || r.v.display_flags == 3);       /* exactly the old or the new value */
        if (r.v.display_flags == 0) old_seen++; else new_seen++;
        cases++;
        if (!cutnow) break;                                            /* the write completed before the cut point */
    }
    CHECK(old_seen > 0 && new_seen > 0 && cases > 20);
    printf("power-loss sweep: %d cut points, old record %d times, new record %d times, never neither\n", cases, old_seen, new_seen);
    /* a cut during the very first write (no record yet) leaves a valid area with or without the record */
    for (long cut = 1; cut < 60; cut++) {
        m17set_t s; fresh(&s, 500u + (uint32_t)cut); other_owners(); m17set_load(&s);
        snapshot_others(snap, lens);
        m17set_change(&s, M17SET_F_BOOT, 0, true, 0);
        F.cut_at = F.ops + cut;
        m17set_flush(&s, 5000);
        bool c = F.cut;
        rfkv_sim_power_on(&F);
        CHECK(rfkv_sim_valid(&F) && others_intact(snap, lens));
        m17set_t r; m17set_init(&r, rfkv_sim_kv(&F), KEY, 1);
        m17set_load_t lt = m17set_load(&r);
        CHECK((lt == M17SET_LOAD_ABSENT && r.v.boot_sound == 1) || (lt == M17SET_LOAD_OK && r.v.boot_sound == 0));
        if (!c) break;
    }
}

static void test_shared_sector_and_rollback(void)
{
    uint8_t snap[3][8]; size_t lens[3]; m17set_t s;
    fresh(&s, 11);
    other_owners();
    snapshot_others(snap, lens);
    size_t count0 = rfkv_sim_count(&F);
    m17set_load(&s);
    m17set_change(&s, M17SET_F_ROLE, M17SET_ROLE_PC, true, 0);
    m17set_change(&s, M17SET_F_BOOT, 0, true, 0);
    CHECK_EQ(m17set_flush(&s, 4000), 1);
    CHECK(others_intact(snap, lens));                                   /* byte for byte, including the unknown future key */
    CHECK_EQ(rfkv_sim_count(&F), count0 + 1);                           /* exactly one new entry */
    /* the record is rewritten in place on the next change: still one entry */
    m17set_change(&s, M17SET_F_GWMON, 0, true, 9000);
    CHECK_EQ(m17set_flush(&s, 12000), 1);
    CHECK_EQ(rfkv_sim_count(&F), count0 + 1);
    CHECK(others_intact(snap, lens));
    /* rollback to RC1 or stock: they never read the key. Their own keys are exactly as they were */
    uint8_t b[8]; size_t l;
    CHECK_EQ(rfkv_sim_get(&F, 0x0100, b, 8, &l), M17SET_KV_OK);
    /* a later firmware grows the record (appended tail + reserved bytes); this firmware rewrites it without losing them */
    uint8_t rec[M17SET_RAW_MAX], rec2[M17SET_RAW_MAX]; size_t n;
    CHECK_EQ(rfkv_sim_get(&F, KEY, rec, sizeof rec, &n), M17SET_KV_OK);
    for (int i = 8; i < 16; i++) rec[i] = (uint8_t)(0x30 + i);
    uint8_t tail[4] = { 9, 8, 7, 6 };
    memcpy(rec + 16, tail, 4);
    { m17set_values_t z = s.v; m17set_encode(&z, rec, 20, rec2); memcpy(rec, rec2, 20); }
    CHECK_EQ(rfkv_sim_put(&F, KEY, rec, 20), M17SET_KV_OK);
    m17set_t r; m17set_init(&r, rfkv_sim_kv(&F), KEY, 1);
    CHECK_EQ(m17set_load(&r), M17SET_LOAD_OK);
    CHECK_EQ(r.raw_len, 20);
    m17set_change(&r, M17SET_F_DISPLAY, 2, true, 0);
    CHECK_EQ(m17set_flush(&r, 5000), 1);
    CHECK_EQ(rfkv_sim_get(&F, KEY, rec2, sizeof rec2, &n), M17SET_KV_OK);
    CHECK(n == 20 && memcmp(rec2 + 8, rec + 8, 12) == 0 && rec2[2] == 2);
    CHECK(others_intact(snap, lens));
}

static void test_wear_and_budget(void)
{
    m17set_t s; fresh(&s, 12);
    m17set_load(&s);
    uint32_t now = 0;
    for (int i = 0; i < 50; i++) {                                    /* 50 operator changes, each flushed */
        m17set_change(&s, M17SET_F_DISPLAY, (uint8_t)(i & 3), true, now);
        now += 3000;
        m17set_flush(&s, now);
    }
    CHECK(s.writes <= 50 && s.writes >= 37);                           /* a change to the same value never writes */
    /* one write = 3 sector erases (J1, journal header, target) and 16 + 1 + 16 + 1 page programs */
    m17set_change(&s, M17SET_F_ROLE, M17SET_ROLE_GATEWAY, true, now);
    m17set_flush(&s, now + 3000);
    CHECK_EQ(F.erases, 3);
    CHECK_EQ(F.busy_ms_max, 3u * RFKV_ERASE_MS_MAX + F.pages * RFKV_PAGE_MS_MAX);
    printf("flash lock held per settings write: %u erases + %u page programs = up to %u ms (datasheet-class maxima)\n",
           F.erases, F.pages, F.busy_ms_max);
}

int main(void)
{
    test_codec();
    test_load_and_no_writes();
    test_states();
    test_gps_never_auto();
    test_power_loss_sweep();
    test_shared_sector_and_rollback();
    test_wear_and_budget();
    T_DONE("test_m17set");
}
