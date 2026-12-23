// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// M17Link settings record (firmware/apps/m17l_settings.c, Phase 11.9 prototype): round trip, defaults, migration
// from version 1, a newer record read by this code, out-of-range values, never-kept tags (sharing, receipts, Host
// TX), corruption, and power cuts at every byte of a save on the RAM flash model. No real flash is touched.
#include <stdio.h>
#include <string.h>

#include "m17l_settings.h"
#include "m17l_msgr.h"

static int fails, checks;

#define CHECK(c, ...) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); \
	printf(__VA_ARGS__); printf("\n"); } } while (0)

#define SEC 256u

static bool same(const m17l_set_t *a, const m17l_set_t *b)
{
	return a->report.gateway == b->report.gateway && a->report.mode == b->report.mode &&
	       a->report.fixed_s == b->report.fixed_s && a->ask_receipt == b->ask_receipt && a->via == b->via && a->layout == b->layout &&
	       a->auto_final == b->auto_final && a->notices_quiet == b->notices_quiet &&
	       a->receipt_wait_min == b->receipt_wait_min && a->home == b->home &&
	       a->role == b->role;
}

static m17l_set_t changed(void)
{
	m17l_set_t s;
	m17l_set_defaults(&s);
	s.ask_receipt = false;
	s.via = 1;
	s.layout = 1;
	s.auto_final = false;
	s.notices_quiet = true;
	s.receipt_wait_min = 5;
	s.home = 4;
	s.role = 1;
	return s;
}

// A record built by hand from TLV bytes (tags, lengths and values as given), with a correct CRC
static size_t hand(uint8_t *out, uint8_t ver, const uint8_t *tlv, size_t n)
{
	out[0] = 'M'; out[1] = '1'; out[2] = '7'; out[3] = 'S';
	out[4] = ver;
	out[5] = (uint8_t)n;
	if (n != 0)
		memcpy(out + 6, tlv, n);
	uint32_t c = m17l_crc32(out, 6 + n);
	for (int i = 0; i < 4; i++)
		out[6 + n + (size_t)i] = (uint8_t)(c >> (8 * i));
	return 6 + n + 4;
}

static void t_roundtrip(void)
{
	m17l_set_t s = changed(), d;
	uint8_t buf[M17L_SET_MAX_BYTES];
	size_t n = m17l_set_encode(&s, M17L_SET_VERSION, buf, sizeof buf);
	CHECK(n == 6 + 24 + 24 + 4, "v4 record length %zu", n);
	m17l_set_report_t r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_OK && r.version == 4, "round trip result %d", r.result);
	CHECK(same(&s, &d), "round trip keeps every field");
	CHECK(r.clamped == 0 && r.ignored == 0 && r.unknown == 0, "nothing clamped or skipped");
	CHECK(m17l_set_encode(&s, M17L_SET_VERSION, buf, n - 1) == 0, "too small a buffer: 0");
	CHECK(m17l_set_encode(&s, 5, buf, sizeof buf) == 0, "an unknown version is not written");
	CHECK(m17l_set_encode(&s, 0, buf, sizeof buf) == 0, "version 0 is not written");
}

static void t_defaults(void)
{
	m17l_set_t d;
	m17l_set_defaults(&d);
	CHECK(d.ask_receipt && d.via == 0 && d.layout == 0 && d.auto_final && !d.notices_quiet &&
	      d.receipt_wait_min == 2 && d.home == 0, "defaults as the radio starts today");
	m17l_set_t s = changed();
	m17l_set_report_t r = m17l_set_decode(NULL, 0, &s);
	CHECK(r.result == M17L_SET_EMPTY && same(&s, &d), "no record: defaults");
}

static void t_migrate_v1(void)
{
	m17l_set_t s = changed(), d;
	uint8_t buf[M17L_SET_MAX_BYTES];
	size_t n = m17l_set_encode(&s, 1, buf, sizeof buf);
	CHECK(n == 6 + 15 + 4, "v1 record length %zu", n);
	m17l_set_report_t r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_MIGRATED && r.version == 1, "v1 is migrated (%d)", r.result);
	CHECK(d.ask_receipt == s.ask_receipt && d.via == s.via && d.layout == s.layout &&
	      d.auto_final == s.auto_final && d.notices_quiet == s.notices_quiet, "v1 fields kept");
	CHECK(d.receipt_wait_min == 2 && d.home == 0, "v2 fields take their defaults");
	// And saved again it is a current record
	n = m17l_set_encode(&d, M17L_SET_VERSION, buf, sizeof buf);
	m17l_set_t e;
	r = m17l_set_decode(buf, n, &e);
	CHECK(r.result == M17L_SET_OK && same(&d, &e), "a migrated record saves as v4");
}

static void t_newer(void)
{
	// A version 5 record with a tag 9 of 3 bytes this code does not know: the known tags still load
	const uint8_t tlv[] = { M17L_SET_T_VIA, 1, 1, 9, 3, 0xAA, 0xBB, 0xCC, M17L_SET_T_LAYOUT, 1, 1 };
	uint8_t buf[M17L_SET_MAX_BYTES];
	size_t n = hand(buf, 5, tlv, sizeof tlv);
	m17l_set_t d;
	m17l_set_report_t r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_NEWER && r.unknown == 1, "newer record: unknown tag skipped (%d, %u)", r.result,
	      r.unknown);
	CHECK(d.via == 1 && d.layout == 1 && d.ask_receipt, "known tags taken, the rest default");
}

static void t_report(void)
{
	m17l_set_t s, d, def;
	m17l_set_defaults(&def);
	s = def;
	s.report.gateway = 123456789u;
	s.report.loc_format = M17L_LOCFMT_D1;
	s.report.mode = M17L_RMODE_FIXED;
	s.report.fixed_s = 120;
	s.report.devtel = true;
	s.report.devtel_s = 900;
	s.report.sharing = M17L_SHARE_BROADCAST;	// never kept: there is no byte for it
	uint8_t buf[M17L_SET_MAX_BYTES];
	size_t n = m17l_set_encode(&s, M17L_SET_VERSION, buf, sizeof buf);
	m17l_set_report_t r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_OK && d.report.gateway == 123456789u && d.report.loc_format == M17L_LOCFMT_D1 &&
	      d.report.mode == M17L_RMODE_FIXED && d.report.fixed_s == 120 && d.report.devtel && d.report.devtel_s == 900,
	      "the reporting configuration round trips");
	CHECK(d.report.sharing == M17L_SHARE_OFF, "sharing is Off however the record was made");
	// A v2 record has none: defaults, and MIGRATED
	n = m17l_set_encode(&s, 2, buf, sizeof buf);
	CHECK(n == 6 + 21 + 4, "v2 record length %zu", n);
	r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_MIGRATED && d.report.gateway == 0 && d.report.mode == def.report.mode,
	      "v2: reporting defaults");
	// A policy the reporting module would refuse (FIXED every 1 s) is dropped whole
	uint8_t tlv[24] = { M17L_SET_T_REPORT, 22 };
	n = m17l_set_encode(&s, M17L_SET_VERSION, buf, sizeof buf);
	memcpy(tlv, buf + 6 + 24, sizeof tlv);
	tlv[2 + 8] = 1;
	tlv[2 + 9] = 0;
	n = hand(buf, 4, tlv, sizeof tlv);
	r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_OK && r.clamped == 1 && d.report.gateway == 0 && d.report.fixed_s == def.report.fixed_s,
	      "an invalid report: defaults");
	tlv[1] = 21;
	n = hand(buf, 4, tlv, sizeof tlv - 1);
	CHECK(m17l_set_decode(buf, n, &d).result == M17L_SET_BAD, "a report of the wrong length: the record is bad");
}

// The two development branches' version 3 records, byte layouts as each wrote them: both migrate
static void t_migrate_v3(void)
{
	m17l_set_t s = changed(), d, def;
	m17l_set_defaults(&def);
	s.report.gateway = 123456789u;
	s.report.mode = M17L_RMODE_FIXED;
	s.report.fixed_s = 120;
	uint8_t buf[M17L_SET_MAX_BYTES];
	size_t n = m17l_set_encode(&s, 3, buf, sizeof buf);
	CHECK(n == 6 + 21 + 24 + 4, "whole v3 length %zu", n);
	m17l_set_report_t r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_MIGRATED && r.unknown == 0 && d.report.gateway == 123456789u && d.report.fixed_s == 120 &&
	      d.home == 4 && d.role == 0, "whole v3 migrated, handheld role");
	uint8_t split[] = { M17L_SET_T_ASK, 1, 0, 8, 6, 0x15, 0xCD, 0x5B, 0x07, 0, 0, 9, 1, 1, 10, 1, 1, 11, 2, 120, 0,
			    12, 2, 0x2C, 1, 13, 2, 60, 0, 14, 2, 30, 0, 15, 2, 10, 0, 16, 1, 1, 17, 2, 0x84, 3, 18, 1, 0, 19, 1, 2 };
	n = hand(buf, 3, split, sizeof split);
	r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_MIGRATED && r.unknown == 0 && r.clamped == 0, "split v3 read (%d %u %u)", r.result, r.unknown,
	      r.clamped);
	CHECK(!d.ask_receipt && d.report.gateway == 123456789u && d.report.loc_format == 1 && d.report.mode == 1 &&
	      d.report.fixed_s == 120 && d.report.stationary_s == 300 && d.report.walking_s == 60 && d.report.vehicle_s == 30 &&
	      d.report.event_min_s == 10 && d.report.devtel && d.report.devtel_s == 900 && d.report.lowbat == 0 && d.role == 2 &&
	      d.report.sharing == M17L_SHARE_OFF, "every split value, role kept, sharing Off");
	m17l_set_t e;
	n = m17l_set_encode(&d, M17L_SET_VERSION, buf, sizeof buf);
	CHECK(m17l_set_decode(buf, n, &e).result == M17L_SET_OK && same(&d, &e) && e.report.devtel_s == 900, "saved again as v4");
	split[19] = 1;	// fixed every 1 s: refused, the reporting defaults instead, the rest taken
	n = hand(buf, 3, split, sizeof split);
	r = m17l_set_decode(buf, n, &d);
	CHECK(r.clamped == 1 && d.report.gateway == 0 && d.report.fixed_s == def.report.fixed_s && d.role == 2, "refused report");
	split[4] = 5;
	CHECK(m17l_set_decode(buf, hand(buf, 3, split, sizeof split), &d).result == M17L_SET_BAD, "wrong split length");
	split[4] = 6;
	CHECK(m17l_set_decode(buf, hand(buf, 4, split, sizeof split), &d).result == M17L_SET_BAD, "split tags only in v3");
}

static void t_clamp(void)
{
	const uint8_t tlv[] = { M17L_SET_T_VIA, 1, 7, M17L_SET_T_LAYOUT, 1, 200, M17L_SET_T_RECEIPT_WAIT, 1, 0,
				M17L_SET_T_HOME, 1, 9, M17L_SET_T_FINALS, 1, 0 };
	uint8_t buf[M17L_SET_MAX_BYTES];
	size_t n = hand(buf, M17L_SET_VERSION, tlv, sizeof tlv);
	m17l_set_t d;
	m17l_set_report_t r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_OK && r.clamped == 4, "four values out of range (%u)", r.clamped);
	CHECK(d.via == 0 && d.layout == 0 && d.receipt_wait_min == 2 && d.home == 0, "out of range: defaults");
	CHECK(!d.auto_final, "the valid value next to them is still taken");
	// The encoder writes defaults for values out of range
	m17l_set_t s;
	m17l_set_defaults(&s);
	s.via = 3;
	s.receipt_wait_min = 99;
	n = m17l_set_encode(&s, M17L_SET_VERSION, buf, sizeof buf);
	r = m17l_set_decode(buf, n, &d);
	CHECK(r.clamped == 0 && d.via == 0 && d.receipt_wait_min == 2, "encoder clamps too");
}

static void t_never_kept(void)
{
	// A record that claims sharing, receipts and the Host TX arm on: none of it is taken
	const uint8_t tlv[] = { M17L_SET_T_NEVER_SHARE_LOC, 1, 1, M17L_SET_T_NEVER_SHARE_BAT, 1, 1,
				M17L_SET_T_NEVER_RECEIPTS, 1, 1, M17L_SET_T_NEVER_HOST_TX, 1, 1, M17L_SET_T_NEVER_SHARING, 1, 1,
				M17L_SET_T_NEVER_TX_ARM, 1, 1, M17L_SET_T_ASK, 1, 0 };
	uint8_t buf[M17L_SET_MAX_BYTES];
	size_t n = hand(buf, M17L_SET_VERSION, tlv, sizeof tlv);
	m17l_set_t d;
	m17l_set_report_t r = m17l_set_decode(buf, n, &d);
	CHECK(r.result == M17L_SET_OK && r.ignored == 6, "six never-kept tags ignored (%u)", r.ignored);
	CHECK(!d.ask_receipt, "the kept tag beside them is taken");
	// m17l_set_t has no field for them, and the encoder never writes a tag at or above 0x80
	m17l_set_t s = changed();
	n = m17l_set_encode(&s, M17L_SET_VERSION, buf, sizeof buf);
	bool high = false;
	for (size_t i = 6; i + 4 < n; i += 2u + buf[i + 1])
		high |= buf[i] >= 0x80;
	CHECK(!high, "no never-kept tag written");
}

static void t_corrupt(void)
{
	m17l_set_t s = changed(), d, def;
	m17l_set_defaults(&def);
	uint8_t buf[M17L_SET_MAX_BYTES], b2[M17L_SET_MAX_BYTES];
	size_t n = m17l_set_encode(&s, M17L_SET_VERSION, buf, sizeof buf);
	// Every single bit flipped: never taken as a different set of values
	unsigned bad = 0, wrong = 0;
	for (size_t i = 0; i < n * 8; i++) {
		memcpy(b2, buf, n);
		b2[i / 8] ^= (uint8_t)(1u << (i % 8));
		m17l_set_report_t r = m17l_set_decode(b2, n, &d);
		bad += r.result == M17L_SET_BAD;
		wrong += !same(&d, &def) && !same(&d, &s);
	}
	CHECK(bad == n * 8, "every bit flip found (%u of %zu)", bad, n * 8);
	CHECK(wrong == 0, "no flipped record gives other values");
	// Truncated, too long, wrong magic, a TLV running past the end (with a good CRC)
	CHECK(m17l_set_decode(buf, n - 1, &d).result == M17L_SET_BAD, "truncated");
	CHECK(m17l_set_decode(buf, 5, &d).result == M17L_SET_BAD, "shorter than a header");
	uint8_t big[M17L_SET_MAX_BYTES + 8] = { 0 };
	CHECK(m17l_set_decode(big, sizeof big, &d).result == M17L_SET_BAD, "longer than any record");
	const uint8_t over[] = { M17L_SET_T_VIA, 5, 1 };
	n = hand(b2, M17L_SET_VERSION, over, sizeof over);
	CHECK(m17l_set_decode(b2, n, &d).result == M17L_SET_BAD && same(&d, &def), "TLV past the end: defaults");
	const uint8_t wide[] = { M17L_SET_T_VIA, 2, 1, 1 };
	n = hand(b2, M17L_SET_VERSION, wide, sizeof wide);
	CHECK(m17l_set_decode(b2, n, &d).result == M17L_SET_BAD, "known tag of the wrong length");
	const uint8_t half[] = { M17L_SET_T_VIA, 1, 1, M17L_SET_T_LAYOUT };
	n = hand(b2, M17L_SET_VERSION, half, sizeof half);
	CHECK(m17l_set_decode(b2, n, &d).result == M17L_SET_BAD && same(&d, &def), "a dangling tag: nothing taken");
	n = hand(b2, 0, NULL, 0);
	CHECK(m17l_set_decode(b2, n, &d).result == M17L_SET_BAD, "version 0");
	n = hand(b2, M17L_SET_VERSION, NULL, 0);
	m17l_set_report_t r = m17l_set_decode(b2, n, &d);
	CHECK(r.result == M17L_SET_OK && same(&d, &def), "an empty record: defaults");
}

static void t_store(void)
{
	static uint8_t mem[2 * SEC];
	m17l_simflash_t sf;
	m17l_simflash_init(&sf, mem, SEC);
	m17l_flash_ops_t f = m17l_simflash_ops(&sf);
	m17l_set_t d, def, a = changed(), b;
	m17l_set_defaults(&def);
	m17l_set_report_t r = m17l_set_load(&f, &d);
	CHECK(r.result == M17L_SET_EMPTY && same(&d, &def), "blank flash: defaults");
	CHECK(m17l_set_save(&f, &a), "save");
	r = m17l_set_load(&f, &d);
	CHECK(r.result == M17L_SET_OK && same(&d, &a), "load what was saved");
	b = a;
	b.layout = 0;
	b.home = 2;
	CHECK(m17l_set_save(&f, &b), "save again");
	r = m17l_set_load(&f, &d);
	CHECK(same(&d, &b), "the newer save wins");
}

// A power cut after every possible number of byte writes of a save: the load gives the old values or the new ones,
// never a mix and never the defaults
static void t_power_cut(void)
{
	static uint8_t mem[2 * SEC];
	m17l_set_t a = changed(), b, d;
	m17l_set_defaults(&b);
	b.layout = 1;
	b.receipt_wait_min = 10;
	unsigned old = 0, neu = 0, other = 0;
	for (long cut = 0; cut < 600; cut++) {
		m17l_simflash_t sf;
		memset(mem, 0xFF, sizeof mem);
		m17l_simflash_init(&sf, mem, SEC);
		m17l_flash_ops_t f = m17l_simflash_ops(&sf);
		m17l_set_save(&f, &a);
		sf.cut_after = cut;
		bool done = m17l_set_save(&f, &b);
		sf.cut_after = -1;
		sf.dead = false;
		m17l_set_load(&f, &d);
		if (same(&d, &a))
			old++;
		else if (same(&d, &b))
			neu++;
		else
			other++;
		if (done && cut > 0 && !same(&d, &b))
			other++;
	}
	CHECK(other == 0, "power cut: always the old or the new values (%u other)", other);
	CHECK(old > 0 && neu > 0, "both outcomes reached (%u old, %u new)", old, neu);
}

#if M17L_REL_POLICY
// FP3's repeat policy lives in the value of ASK: 1 (all an older image wrote) means three transmissions
static void t_attempts(void)
{
	m17l_set_t s, d;
	uint8_t buf[M17L_SET_MAX_BYTES];
	m17l_set_defaults(&s);
	CHECK(s.attempts == 3, "default attempts %u", s.attempts);
	for (uint8_t a = 1; a <= 3; a++) {
		s.attempts = a;
		size_t n = m17l_set_encode(&s, M17L_SET_VERSION, buf, sizeof buf);
		CHECK(m17l_set_decode(buf, n, &d).result == M17L_SET_OK && d.ask_receipt && d.attempts == a, "%u attempts read back as %u", a, d.attempts);
	}
	s.ask_receipt = false;
	size_t n = m17l_set_encode(&s, M17L_SET_VERSION, buf, sizeof buf);
	m17l_set_decode(buf, n, &d);
	CHECK(!d.ask_receipt && d.attempts == 3, "receipts off: %u", d.attempts);
	for (unsigned v = 0; v < 256; v++) {
		const uint8_t tlv[] = { M17L_SET_T_ASK, 1, (uint8_t)v };
		n = hand(buf, M17L_SET_VERSION, tlv, sizeof tlv);
		m17l_set_decode(buf, n, &d);
		CHECK(d.attempts >= 1 && d.attempts <= 3 && (v != 1 || d.attempts == 3), "kept value %u reads as %u attempts", v, d.attempts);
	}
}
#endif

int main(void)
{
#if M17L_REL_POLICY
	t_attempts();
#endif
	t_roundtrip();
	t_defaults();
	t_migrate_v1();
	t_newer();
	t_report();
	t_migrate_v3();
	t_clamp();
	t_never_kept();
	t_corrupt();
	t_store();
	t_power_cut();
	printf("m17l_settings: %d checks, %d failures\n", checks, fails);
	return fails != 0;
}
