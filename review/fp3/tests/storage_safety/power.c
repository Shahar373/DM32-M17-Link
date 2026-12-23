// SPDX-License-Identifier: MIT
// FP3 review: power cuts at every flash unit of settings saves, kept-preference writes, channel and zone deletion, and seeded
// random sequences with cuts in the recovery too, over the real core/storage, core/settings, core/codeplug and
// core/m17link/m17link_prefs_kv.c. `power MODE [SEED] [ROUNDS]`; prints counts, exits 1 on a broken invariant. HOST, SYNTHETIC
#include <stddef.h>
#include "codeplug/codeplug.h"
#include "codeplug/codeplug_kv.h"
#include "codeplug/codeplug_tag.h"
#include "codeplug/m17link_chguard.h"
#include "codeplug/zone_edit.h"
#include "cps/cps_openfw.h"
#include "m17link/m17link_prefs.h"
#include "settings/settings.h"
#include "storage/storage.h"
#include "nor.h"

#define NCH	12
#define KEY_NEW	0x8D17u
#define KEY_OLD	0x7D17u
static uint32_t ms;

// The firmware's static data (build.py puts it in these sections): as linked, at every start
extern uint8_t __start_fwbss[], __stop_fwbss[], __start_fwdata[] __attribute__((weak)), __stop_fwdata[] __attribute__((weak));
static uint8_t *ram0;
static void ram_reset(void)
{
	size_t nd = (size_t)(__stop_fwdata - __start_fwdata), nb = (size_t)(__stop_fwbss - __start_fwbss);
	if (ram0 == NULL) {
		ram0 = malloc(nd + 1u);
		memcpy(ram0, __start_fwdata, nd);
	}
	memcpy(__start_fwdata, ram0, nd);
	memset(__start_fwbss, 0, nb);
}

static void boot(void)
{
	nor_on();
	ram_reset();
	storage_init();
	settings_init();
	codeplug_init();
	zone_edit_settle();
	storage_job_poll();
}

static void put(uint16_t n, const char *name, uint8_t mode)
{
	channel_t c;
	memset(&c, 0, sizeof c);
	strcpy(c.name, name);
	c.rx_hz = c.tx_hz = 145000000u + n * 12500u;
	c.mode = mode;
	c.power = CODEPLUG_POWER_DEFAULT;
	c.color_code = c.timeslot = 1;
	(void)codeplug_set_channel(n, &c);
}
static void base(void)
{
	nor_create();
	boot();
	for (uint16_t n = 1; n <= NCH; n++) { char s[17]; snprintf(s, sizeof s, "CH%02u", n); put(n, s, RADIO_MODE_FM); }
	for (int i = 0; i < 4; i++) {
		zone_t z;
		memset(&z, 0, sizeof z);
		snprintf(z.name, sizeof z.name, "Zone%c", 'A' + i);
		z.count = 2;
		z.channels[0] = (uint16_t)(1 + 2 * i);
		z.channels[1] = (uint16_t)(2 + 2 * i);
		CHECK(zone_edit_create(&z, NULL) == ZONE_EDIT_OK);
	}
	CHECK(zone_edit_delete(0) == ZONE_EDIT_OK);	// the stored copy of "All channels": it holds every channel
	CHECK(codeplug_kv_set_u32(CODEPLUG_KEY_ARS_SERVER, 12345u));
}
static uint8_t rec(uint8_t *b, uint32_t v)
{
	m17l_set_t s;
	m17l_set_defaults(&s);
	s.report.gateway = 1000u + v;
	s.role = (uint8_t)(v % 3u);
	return (uint8_t)m17l_set_encode(&s, M17L_SET_VERSION, b, M17L_SET_MAX_BYTES);
}
static bool pref_put(uint32_t v)
{
	uint8_t b[M17L_SET_MAX_BYTES];
	uint8_t n = rec(b, v);
	bool q = m17l_prefs_port_write(b, n);
	storage_job_poll();
	return q && !m17l_prefs_port_failed();
}
static int pref_get(void)	// the value, -1 none, -2 locked or unreadable
{
	uint8_t b[M17L_SET_MAX_BYTES];
	int n = m17l_prefs_port_read(b, sizeof b);
	m17l_set_t s;
	if (n == 0) return -1;
	if (n < 0 || m17l_set_decode(b, (size_t)n, &s).result != M17L_SET_OK) return -2;
	int v = (int)s.report.gateway - 1000;
	return s.role == v % 3 ? v : -2;
}
static bool ars_ok(void) { uint32_t v = 0; return codeplug_kv_get_id(CODEPLUG_KEY_ARS_SERVER, &v) && v == 12345u; }

// ---- settings ----
static bool set_save(uint8_t v)
{
	settings_t *s = settings_begin();
	s->squelch = v;			// page 0
	s->dual_b = (uint16_t)(v * 3u);	// page 1's first field
	settings_end(ms += 5000);
	return settings_flush();
}
static int set_get(void)
{
	settings_t s;
	settings_read(&s);
	return s.dual_b == s.squelch * 3u ? s.squelch : -1;
}
static uint64_t set_cost(uint8_t v) { uint64_t u = nor_units; CHECK(set_save(v)); return nor_units - u; }
static void settings_one(uint8_t v, uint64_t cut, unsigned torn, unsigned *old, unsigned *neu)
{
	nor_back();
	boot();
	nor_cut(cut, torn);
	(void)set_save((uint8_t)(v + 1));
	boot();
	settings_stats_t st;
	settings_get_stats(&st);
	int g = set_get();
	snprintf(where, sizeof where, "settings v=%u cut=%llu torn=%u got=%d load=%u", v, (unsigned long long)cut, torn, g, st.load);
	CHECK((g == v || g == v + 1) && st.load == SETTINGS_LOADED && storage_ready());
	*old += g == v;
	*neu += g == v + 1;
	CHECK(set_save((uint8_t)(v + 2)));	// the next save works and lasts
	boot();
	CHECK(set_get() == v + 2);
}
static void m_settings(uint32_t rounds)
{
	unsigned old = 0, neu = 0, n = 0, wrap = 0;
	// 8 slots to a turn: every ring position, among them those whose page 1 or page 0 record erases a sector
	nor_create();
	boot();
	for (uint8_t v = 1; v <= 100; v++) {
		CHECK(set_save(v));
		nor_keep();
		settings_stats_t a, b;
		boot();
		settings_get_stats(&a);
		uint64_t cost = set_cost((uint8_t)(v + 1));
		settings_get_stats(&b);
		bool erases = b.erases != a.erases;
		wrap += erases;
		// every unit for the saves that erase (up to three of them) and one that doesn't; else a random sample
		if ((erases && wrap <= 3) || v == 3)
			for (unsigned t = 0; t < 3; t++)
				for (uint64_t c = 0; c <= cost; c++, n++) settings_one(v, c, t, &old, &neu);
		else
			for (uint32_t k = 0; k < rounds; k++, n++) settings_one(v, rnd() % (cost + 1u), rnd() % 3u, &old, &neu);
		nor_back();
		boot();
	}
	CHECK(old > 100 && neu >= 9 && wrap > 5);	// new only from the last commit byte on
	// The sequence number near its wrap: the ring's records re-stamped so that the next saves cross 2^32
	nor_create();
	boot();
	CHECK(set_save(1));
	for (uint32_t a = 0x711000u; a < 0x719000u; a += 256u)
		if (storage_slot_check(nor + a) == STORAGE_SLOT_VALID) {
			uint32_t len = nor[a + 10] | nor[a + 11] << 8, seq = nor[a + 4] | nor[a + 5] << 8;
			if (((nor[a + 8] | nor[a + 9] << 8) & 0xFFFu) == 0) { memset(nor + a, 0xFF, 256); continue; }	// the ownership mark
			seq += 0xFFFFFFF0u;
			memcpy(nor + a + 4, &seq, 4);
			uint32_t crc = storage_crc32(0, nor + a, 12 + len);
			memcpy(nor + a + 12 + len, &crc, 4);
		}
	for (uint8_t v = 2; v < 90; v++) {
		boot();
		snprintf(where, sizeof where, "wrap v=%u", v);
		CHECK(set_get() == v - 1);
		CHECK(set_save(v));
	}
	printf("settings: %u cuts, %u old, %u new, %u saves with an erase\n", n, old, neu, wrap);
}

// ---- kept preferences ----
static void m_prefs(void)
{
	base();
	CHECK(pref_put(5) && pref_get() == 5);
	nor_keep();
	uint64_t u = nor_units;
	CHECK(pref_put(6));
	uint64_t cost = nor_units - u;
	unsigned old = 0, neu = 0, n = 0;
	for (unsigned t = 0; t < 3; t++)
		for (uint64_t c = 0; c <= cost; c += (c % 4096u) < 40 || (c % 4096u) > 4060 ? 1 : 13, n++) {
			nor_back();
			boot();
			nor_cut(c, t);
			(void)pref_put(6);
			// a second cut inside the recovery, half of the time
			if (n & 1) {
				nor_on();
				ram_reset();
				nor_cut(rnd() % 4200u, rnd() % 3u);
				(void)storage_init();
			}
			boot();
			int g = pref_get();
			snprintf(where, sizeof where, "prefs cut=%llu torn=%u got=%d", (unsigned long long)c, t, g);
			CHECK((g == 5 || g == 6) && ars_ok() && codeplug_channel_used(NCH) && codeplug_zone_count() == 4);
			old += g == 5;
			neu += g == 6;
			CHECK(pref_put(7) && pref_get() == 7);
		}
	CHECK(old > 10 && neu > 10);
	// An FP2 record (key 0x7D17) is read only while there is no record of ours, and a damaged one of ours never falls back to it
	uint8_t b[M17L_SET_MAX_BYTES];
	uint8_t len = rec(b, 77);
	CHECK(codeplug_kv_set(KEY_OLD, b, len) && pref_get() == 7);
	rec(b, 7);
	b[len - 1] ^= 1;
	CHECK(codeplug_kv_set(KEY_NEW, b, len) && pref_get() == -2);
	// Back to FP2 (the same store without this key): settings, channels and another key are written, and a CPS that knows no
	// keys writes 0xFF over the area; then FP2.1 again
	CHECK(pref_put(8));
	for (uint8_t v = 1; v < 80; v++) { boot(); CHECK(set_save(v)); }
	put(3, "Renamed", RADIO_MODE_FM);
	CHECK(codeplug_kv_set_u32(CODEPLUG_KEY_ARS_SERVER, 1u));
	static uint8_t ff[4096];
	memset(ff, 0xFF, sizeof ff);
	CHECK(codeplug_kv_commit(0x70E000u, ff));
	boot();
	CHECK(pref_get() == 8);
	printf("prefs: %u cuts, %u old, %u new\n", n, old, neu);
}

// ---- channel and zone deletion ----
static bool chan_name(uint16_t n, const char *want)
{
	char s[CODEPLUG_NAME_LEN + 1];
	return codeplug_channel_used(n) && codeplug_channel_name(n, s) && strcmp(s, want) == 0;
}
static bool others(uint16_t but)
{
	for (uint16_t n = 1; n <= NCH; n++) {
		char s[17];
		snprintf(s, sizeof s, "CH%02u", n);
		channel_t c;
		if (n != but && !(chan_name(n, s) && codeplug_channel(n, &c) && c.rx_hz == 145000000u + n * 12500u)) return false;
	}
	return ars_ok();
}
static bool guarded_delete(uint16_t n)
{
	static zone_t z;
	return m17link_chg_delete(n, 0, 0, 0, &z, NULL) == M17LINK_CHG_OK && codeplug_delete_channel(n);
}
static void m_delete(void)
{
	base();
	// channel 11 is of another kind: its record, and a tag in the settings area (two journaled writes to delete it)
	uint8_t tag[8] = { CODEPLUG_KIND_M17, 0xFF, 0, 0, CODEPLUG_TAG_TX | CODEPLUG_TAG_BASE_OWN, 0, 0, 0 };
	uint16_t chk = codeplug_name_check("CH11");
	tag[2] = (uint8_t)chk;
	tag[3] = (uint8_t)(chk >> 8);
	CHECK(codeplug_kv_set(CODEPLUG_KEY_CH_TAG + 10u, tag, sizeof tag));
	channel_t c;
	CHECK(codeplug_channel(11, &c) && c.kind == CODEPLUG_KIND_M17);
	CHECK(set_save(9));
	nor_keep();
	uint64_t u = nor_units;
	CHECK(guarded_delete(11));
	uint64_t cost = nor_units - u;
	unsigned gone = 0, kept = 0, stale = 0, n = 0;
	for (unsigned t = 0; t < 3; t++)
		for (uint64_t k = 0; k <= cost; k += (k % 4096u) < 40 || (k % 4096u) > 4060 ? 1 : 29, n++) {
			nor_back();
			boot();
			nor_cut(k, t);
			(void)guarded_delete(11);
			boot();
			snprintf(where, sizeof where, "delete cut=%llu torn=%u", (unsigned long long)k, t);
			CHECK(others(11) && codeplug_zone_count() == 4 && set_get() == 9);
			bool have = codeplug_channel(11, &c);
			CHECK(!have || (c.kind == CODEPLUG_KIND_M17 && chan_name(11, "CH11")));	// whole or gone
			kept += have;
			gone += !have;
			codeplug_tag_t tg;
			if (!have && codeplug_tag_read(11, &tg)) stale++;
			if (!have) {	// a plain channel written there later, under the same name, is plain
				put(11, "CH11", RADIO_MODE_FM);
				CHECK(codeplug_channel(11, &c) && c.kind == CODEPLUG_KIND_NONE && c.mode == RADIO_MODE_FM);
			}
		}
	CHECK(gone && kept && stale);
	printf("delete: %u cuts, %u kept, %u gone, %u with a tag left behind (harmless)\n", n, kept, gone, stale);

	// a zone ahead of the zone in use is deleted: the saved index must still name the zone in use (ZoneC)
	base();
	settings_t *s = settings_begin();
	s->zone_index = 2;
	settings_end(ms += 5000);
	CHECK(settings_flush());
	nor_keep();
	u = nor_units;
	CHECK(zone_edit_delete(0) == ZONE_EDIT_OK);
	cost = nor_units - u;
	gone = kept = n = 0;
	for (unsigned t = 0; t < 3; t++)
		for (uint64_t k = 0; k <= cost; k += k < 900 || k > cost - 900 || (k % 4096u) < 40 ? 1 : 17, n++) {
			nor_back();
			boot();
			nor_cut(k, t);
			(void)zone_edit_delete(0);
			boot();
			static zone_t z;
			settings_t now;
			settings_read(&now);
			snprintf(where, sizeof where, "zone delete cut=%llu torn=%u index=%u zones=%u", (unsigned long long)k, t, now.zone_index, codeplug_zone_count());
			CHECK(codeplug_zone(now.zone_index, &z) && strcmp(z.name, "ZoneC") == 0 && others(0));
			gone += codeplug_zone_count() == 3;
			kept += codeplug_zone_count() == 4;
		}
	CHECK(gone && kept && gone + kept == n);
	printf("zone: %u cuts, %u kept, %u gone\n", n, kept, gone);
}

// ---- random sequences, with cuts in the recovery too ----
typedef struct { char ch[NCH + 1][8]; char zone[8][8]; int zones, set, pref; } model_t;
static model_t seen(void)
{
	model_t m;
	memset(&m, 0, sizeof m);
	for (uint16_t n = 1; n <= NCH; n++) {
		char s[CODEPLUG_NAME_LEN + 1] = "";
		if (codeplug_channel_used(n)) codeplug_channel_name(n, s);
		memcpy(m.ch[n], s, 7);
	}
	m.zones = codeplug_zones_stored() ? codeplug_zone_count() : 0;
	for (int i = 0; i < m.zones && i < 8; i++) {
		static zone_t z;
		if (codeplug_zone((uint16_t)i, &z)) memcpy(m.zone[i], z.name, 7);
	}
	m.set = set_get();
	m.pref = pref_get();
	return m;
}
static void step(uint32_t op, uint32_t arg)
{
	char s[8];
	snprintf(s, sizeof s, "N%u", arg % 1000u);
	uint16_t n = (uint16_t)(9 + arg % 4);
	switch (op) {
	case 0: (void)set_save((uint8_t)(arg % 200u)); break;
	case 1: (void)pref_put(arg % 5000u); break;
	case 2: put(n, s, RADIO_MODE_FM); break;
	case 3: (void)guarded_delete(n); break;
	case 4: (void)zone_edit_rename((uint16_t)(arg % 4u), s); break;
	case 5: if (codeplug_zone_count() > 2) (void)zone_edit_delete((uint16_t)(arg % (uint32_t)codeplug_zone_count())); break;
	default: if (codeplug_zone_count() < 6) (void)zone_edit_new(s, NULL);
	}
}
static void m_random(uint32_t rounds)
{
	base();
	CHECK(set_save(1) && pref_put(1));
	unsigned cuts = 0;
	for (uint32_t i = 0; i < rounds; i++) {
		uint32_t op = rnd() % 7u, arg = rnd();
		model_t a = seen();
		nor_keep();
		uint64_t u = nor_units;
		step(op, arg);
		uint64_t cost = nor_units - u;
		boot();
		model_t b = seen();
		if (rnd() % 3u == 0) continue;		// this one ran to its end
		nor_back();
		boot();
		nor_cut(rnd() % (cost + 1u), rnd() % 3u);
		step(op, arg);
		for (unsigned k = rnd() % 4u; k > 0; k--) {	// and again while it recovers
			nor_on();
			ram_reset();
			nor_cut(rnd() % (rnd() % 2u ? 5000u : 30u), rnd() % 3u);
			storage_init();
			settings_init();
			codeplug_init();
			zone_edit_settle();
		}
		boot();
		cuts++;
		model_t c = seen();
		snprintf(where, sizeof where, "random round %u op %u arg %u", i, op, arg);
		CHECK(storage_ready() && (memcmp(&c, &a, sizeof c) == 0 || memcmp(&c, &b, sizeof c) == 0) && ars_ok());
	}
	printf("random: %u rounds, %u cut\n", rounds, cuts);
}

// ---- a flash operation that fails while the radio runs on, then a cut in the next settings-area write ----
// partial: the failed erase left the sector damaged, and no power cut follows at all
static void m_stale(bool partial)
{
	base();
	CHECK(pref_put(1) && others(0));
	nor_keep();
	unsigned lost = 0, n = 0;
	uint32_t sector = 0;
	for (uint32_t c = 0; c < (partial ? 1u : 4200u); c += 7, n++) {
		nor_back();
		boot();
		// the sector of the channels, found by its content; its erase fails once inside a channel write
		for (uint32_t a = 0x700000u; a < 0x710000u && !sector; a += NOR_SEC)
			for (uint32_t i = 0; i < NOR_SEC - 4; i++) if (memcmp(nor + a + i, "CH05", 4) == 0) sector = a;
		nor_fail_erase = sector;
		nor_fail_partial = partial;
		nor_failed_now = false;
		put(12, "CH12b", RADIO_MODE_FM);
		CHECK(nor_failed_now);
		nor_fail_erase = 1;
		CHECK(partial || others(12));
		if (partial) {			// the journal can still put it right: a restart alone loses nothing
			static uint8_t keep[NOR_SEC * 16];
			memcpy(keep, nor + 0x700000u, sizeof keep);
			static uint8_t jr[NOR_SEC * 2];
			memcpy(jr, nor + 0x719000u, sizeof jr);
			CHECK(!others(12));
			boot();
			CHECK(others(12));
			memcpy(nor + 0x700000u, keep, sizeof keep);
			memcpy(nor + 0x719000u, jr, sizeof jr);
		} else {
			nor_cut(c, 1);
		}
		(void)pref_put(2);
		boot();
		if (!others(12)) lost++;
	}
	printf("stale: %u runs after one failed erase of 0x%06X, channels lost in %u\n", n, sector, lost);
	snprintf(where, sizeof where, "stale journal");
	CHECK(lost == 0);
}

// ---- ST-07: the sector of the channels is worn out for good. Its own write fails; everything else can still be saved ----
static void m_worn(void)
{
	base();
	CHECK(pref_put(1));
	boot();
	uint32_t sector = 0;
	for (uint32_t a = 0x700000u; a < 0x710000u && !sector; a += NOR_SEC)
		for (uint32_t i = 0; i < NOR_SEC - 4; i++) if (memcmp(nor + a + i, "CH05", 4) == 0) sector = a;
	CHECK(sector != 0);
	nor_worn = sector;
	put(12, "CH12b", RADIO_MODE_FM);
	unsigned saved = 0;
	for (uint32_t i = 0; i < 8; i++) {
		saved += pref_put(2 + i % 2) && pref_get() == (int)(2 + i % 2);
		if (i % 3 == 2) boot();
	}
	printf("worn: 8 preference writes beside the worn sector 0x%06X, %u saved\n", sector, saved);
	CHECK(saved == 8);
	nor_worn = 1;
}

// ---- a first start on a radio whose data flash above 0x700000 holds somebody else's data (factory firmware: radio B) ----
static void m_foreign(void)
{
	static const char *what[] = { "random", "zeroes", "text", "one sector in three" };
	for (unsigned k = 0; k < 4; k++) {
		nor_create();
		for (uint32_t a = FLOOR; a < NOR_SIZE; a++)
			nor[a] = k == 0 ? (uint8_t)rnd() : k == 1 ? 0 : k == 2 ? (uint8_t)(a % 64 < 32 ? 'A' + a % 26 : a >> 12)
				: (a / NOR_SEC % 3 == 0 ? (uint8_t)rnd() : 0xFF);
		nor_keep();
		boot();
		snprintf(where, sizeof where, "foreign %s", what[k]);
		bool ready = storage_ready(), saved = set_save(7), pref = pref_put(2);
		put(3, "NEW", RADIO_MODE_FM);
		bool same = memcmp(nor + FLOOR, nor_snap + FLOOR, NOR_SIZE - FLOOR) == 0;
		printf("foreign %s: ready %d, settings saved %d, preference saved %d, flash unchanged %d\n", what[k], ready, saved, pref, same);
		CHECK(!ready && !saved && !pref && same);
	}
}

// ---- which data-flash sectors decide at a start whether the areas are ours (K18). Blank bitmaps mark every record as used, so
// the whole set is read; a zone layout byte up to 4 means longer zone records, so both kinds are started ----
static uint8_t seen_sec[NOR_SIZE / NOR_SEC];
static void note_read(uint32_t a, uint8_t *b, uint32_t n)
{
	(void)b;
	for (uint32_t s = a / NOR_SEC; n && s <= (a + n - 1u) / NOR_SEC; s++) seen_sec[s] = 1;
}
static void m_reads(void)
{
	for (unsigned layout = 0; layout < 2; layout++) {
		nor_create();
		if (layout == 0) nor[0x70806Fu] = 0;
		nor_rhook = note_read;
		boot();
		(void)pref_get();
		(void)ars_ok();
		nor_rhook = NULL;
	}
	printf("sectors");
	for (uint32_t s = FLOOR / NOR_SEC; s < NOR_SIZE / NOR_SEC; s++) if (seen_sec[s]) printf(" 0x%06X", s * NOR_SEC);
	printf("\n");
}

// ---- the other direction: all of those sectors erased, everything else above 0x700000 random: the radio must own its areas ----
static void m_only(const char *list)
{
	nor_create();
	for (uint32_t a = FLOOR; a < NOR_SIZE; a++) nor[a] = (uint8_t)rnd();
	for (const char *p = list; p && *p; p = strchr(p, ',') ? strchr(p, ',') + 1 : NULL)
		memset(nor + strtoul(p, NULL, 0), 0xFF, NOR_SEC);
	boot();
	bool ready = storage_ready(), saved = set_save(7), pref = pref_put(2);
	put(3, "NEW", RADIO_MODE_FM);
	boot();
	channel_t c;
	bool kept = codeplug_channel(3, &c) && strcmp(c.name, "NEW") == 0;
	printf("only: ready %d, settings %d %d, preference %d %d, channel kept %d, foreign codeplug %d\n",
	       ready, saved, set_get(), pref, pref_get(), kept, codeplug_foreign());
}

// ---- for tools/q128_startup_check.py: start on the data flash a list of patches makes (address, length, bytes) and print what
// the firmware decided ----
static void m_patches(const char *path)
{
	nor_create();
	FILE *f = fopen(path, "rb");
	uint32_t h[2];
	while (f && fread(h, 4, 2, f) == 2 && h[0] >= FLOOR && (uint64_t)h[0] + h[1] <= NOR_SIZE && fread(nor + h[0], 1, h[1], f) == h[1]) {}
	if (f) fclose(f);
	boot();
	uint16_t good, bad, len, n;
	codeplug_evidence(&good, &bad);
	printf("%d %d %u %u %d\n", storage_region() == STORAGE_REGION_FOREIGN, codeplug_foreign(), good, bad,
	       codeplug_foreign() ? -1 : (int)codeplug_kv_info(&len, &n));
}

// ---- factory reset, as ui_svc_storage.c factory_reset_job does it ----
#if CONFIG_M17LINK_HD_TX
bool m17link_prefs_forget(void);
#endif
static void m_reset(void)
{
	base();
	CHECK(pref_put(4) && set_save(9));
	settings_t *s = settings_begin();
	settings_defaults(s);
	settings_end(ms += 5000);
	CHECK(settings_flush() && storage_native_erase() != STORAGE_NATIVE_FAILED);
#if CONFIG_M17LINK_HD_TX
	CHECK(m17link_prefs_forget());
#endif
	boot();
	int g = pref_get();
	printf("factory reset: kept preferences %s\n", g == 4 ? "still there (gateway and role)" : "gone");
	CHECK(g == -1);
}

// ---- one byte of a buffer in the modem's SRAM changes under the store (a codec that touches more than was measured) ----
static uint32_t hits;
static bool is_ring(uint32_t a) { return a >= 0x711000u && a < 0x719000u; }
static void flip_mark(uint32_t a, uint8_t *b, uint32_t n) { if (is_ring(a) && n == 16 && hits++ == 0) b[14] ^= 0x10; }
static void flip_back(uint32_t a, uint8_t *b, uint32_t n) { if (is_ring(a) && n == 256 && nor_units && hits++ == 0) b[40] ^= 0x10; }
static bool in_save;
static void flip_readback(uint32_t a, uint8_t *b, uint32_t n)
{
	if (in_save && is_ring(a) && n == 256 && nor[a] != 0xFF && hits++ == 0) b[40] ^= 0x10;
}
static uint8_t *sector_buf;
static void flip_sector(uint32_t a) { if (a == 0x71A000u && hits++ == 0) sector_buf[2048] ^= 0x10; }
static void m_cold(void)
{
	// storage.c region_slot, the one source of a flash write among the three: the ownership mark, no user data
	nor_create();
	nor_on();
	ram_reset();
	nor_whook = flip_mark;
	(void)storage_init();
	nor_whook = NULL;
	bool now = storage_ready();
	unsigned bad = 0, good = 0;
	for (uint32_t a = 0x711000u; a < 0x719000u; a += 256u) {
		storage_slot_t st = storage_slot_check(nor + a);
		good += st == STORAGE_SLOT_VALID;
		bad += st == STORAGE_SLOT_TORN || st == STORAGE_SLOT_OTHER;
	}
	printf("mark: hit %u, ready %d, slots valid %u, bad %u", hits, now, good, bad);
	CHECK(hits > 0 && good == 0 && bad == 1);	// the CRC in the record gives it away, though only at the next start
	boot();
	printf(", next start ready %d\n", storage_ready());
	CHECK(storage_ready() && set_save(3));
	boot();
	CHECK(set_get() == 3);
	// settings.c slot_buf: the read back differs, the record is written again; the set that lasts is right
	hits = 0;
	in_save = true;
	nor_rhook = flip_readback;
	bool saved = set_save(4);
	nor_rhook = NULL;
	in_save = false;
	boot();
	printf("slot_buf in a save: hit %u, saved %d, next start reads %d\n", hits, saved, set_get());
	CHECK(hits > 0 && set_get() == 4);
	hits = 0;
	nor_rhook = flip_back;			// and at start: an older set or the defaults, never a changed value
	boot();
	nor_rhook = NULL;
	printf("slot_buf at start: hit %u, reads %d\n", hits, set_get());
	CHECK(hits > 0 && set_get() >= 0);
}
static void m_sector(void)
{
	// storage.c buffer (in the modem's SRAM in the base build already): changed between the read of the sector and its program
	base();
	sector_buf = storage_buffer_acquire();
	storage_buffer_release();
	uint32_t at = 0;
	for (uint32_t a = 0x700000u; a < 0x710000u && !at; a += NOR_SEC)
		for (uint32_t i = 0; i < NOR_SEC - 4; i++) if (memcmp(nor + a + i, "CH05", 4) == 0) at = a;
	uint8_t was = nor[at + 2048];
	hits = 0;
	nor_hook = flip_sector;
	channel_t c;
	memset(&c, 0, sizeof c);
	strcpy(c.name, "CH12b");
	c.rx_hz = c.tx_hz = 145150000u;
	c.mode = RADIO_MODE_FM;
	bool ok = codeplug_set_channel(12, &c);
	nor_hook = NULL;
	printf("sector buffer: hit %u, write reported %d, another channel's byte 0x%02X -> 0x%02X\n", hits, ok, was, nor[at + 2048]);
	CHECK(hits > 0);
	CHECK(!ok || nor[at + 2048] == was);
}

// ---- the CPS on the cable ----
static uint8_t rep[4096];
static size_t rep_n;
static void cw(const uint8_t *b, size_t n) { if (rep_n + n <= sizeof rep) { memcpy(rep + rep_n, b, n); rep_n += n; } }
static uint32_t cps_ms = 100000;
static bool cps_req(const uint8_t *b, size_t n)
{
	rep_n = 0;
	cps_feed(b, n, cps_ms += 5);
	return rep_n >= 1 && rep[0] == b[0];
}
static void m_cps(void)
{
	base();
	CHECK(pref_put(4));
	static const cps_io_t io = { .write = cw };
	cps_init(&io);
	unsigned ok = 0, refused = 0;
	for (uint32_t s = 0; s < 0x1100; s++) {		// the whole chip and past its end
		uint32_t a = s * NOR_SEC;
		bool may = (a >= 0x700000u && a < 0x710000u) || (a >= 0x720000u && a < 0xF00000u);
		if (may && s % 97 != 0 && a != 0x70E000u) continue;	// a sample of the allowed ones
		uint8_t x1[5] = { 'X', 1, (uint8_t)(s >> 16), (uint8_t)(s >> 8), (uint8_t)s };
		uint8_t x2[12] = { 'X', 2, (uint8_t)(a >> 24), (uint8_t)(a >> 16), (uint8_t)(a >> 8), (uint8_t)a, 0, 4, 0, 0, 0, 0 };
		uint8_t x3[2] = { 'X', 3 };
		bool got = cps_req(x1, 5);
		(void)cps_req(x2, 12);
		(void)cps_req(x3, 2);
		snprintf(where, sizeof where, "cps sector 0x%06X", a);
		CHECK(got == may);
		ok += got;
		refused += !got;
	}
	CHECK(pref_get() == 4);		// a damaged settings area from the PC is not taken over a good one
	printf("cps: %u sectors taken, %u refused\n", ok, refused);
}

int main(int argc, char **argv)
{
	const char *m = argc > 1 ? argv[1] : "";
	rs = argc > 2 ? (uint32_t)strtoul(argv[2], NULL, 0) | 1u : 1u;
	uint32_t rounds = argc > 3 ? (uint32_t)atoi(argv[3]) : 20;
	if (!strcmp(m, "settings")) m_settings(rounds);
	else if (!strcmp(m, "prefs")) m_prefs();
	else if (!strcmp(m, "delete")) m_delete();
	else if (!strcmp(m, "random")) m_random(rounds);
	else if (!strcmp(m, "stale")) m_stale(false);
	else if (!strcmp(m, "stale1")) m_stale(true);
	else if (!strcmp(m, "worn")) m_worn();
	else if (!strcmp(m, "foreign")) m_foreign();
	else if (!strcmp(m, "reads")) m_reads();
	else if (!strcmp(m, "patches")) m_patches(argc > 4 ? argv[4] : "");
	else if (!strcmp(m, "only")) m_only(argc > 4 ? argv[4] : "");
	else if (!strcmp(m, "reset")) m_reset();
	else if (!strcmp(m, "cps")) m_cps();
	else if (!strcmp(m, "cold")) m_cold();
	else if (!strcmp(m, "sector")) m_sector();
	else return 2;
	CHECK(nor_bad == 0);
	for (uint32_t i = 0; i < FLOOR; i++)
		if (nor[i] != (i % 251 == 0 ? (uint8_t)(i >> 8) : 0xFF)) { printf("FAIL: maker's data changed at 0x%06X\n", i); fails++; break; }
	printf("%d failures, %u writes outside our areas, %u programs over unerased bits\n", fails, nor_bad, nor_noerase);
	return fails != 0;
}
