// SPDX-License-Identifier: MIT
// FP3 review: can a stored preference record make the radio transmit after a restart? Random and hand-made records with a
// correct CRC go through m17l_set_decode and the same calls as m17link_prefs.c apply(); the application then runs simulated
// hours with a good fix, an able and free radio. HOST, SYNTHETIC
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "m17l_apps.h"
#include "m17l_settings.h"

static uint32_t rs = 1, now_ms = 1000, sent;
static int fails;
static uint32_t rnd(void) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return rs; }
#define CHECK(c) do { if (!(c) && fails++ < 10) printf("FAIL line %d: %s\n", __LINE__, #c); } while (0)

static uint32_t o_now(void *c) { (void)c; return now_ms; }
static uint64_t o_own(void *c) { (void)c; return 12345678u; }
static bool yes(void *c) { (void)c; return true; }
static uint32_t chan(void *c) { (void)c; return 7; }
static void inputs(void *c, m17l_rsrc_pos_t *p, m17l_rsrc_dev_t *d, bool *fr)
{
	(void)c;
	memset(p, 0, sizeof *p);
	memset(d, 0, sizeof *d);
	p->have = p->receiver = p->gps_on = true;
	p->lat_e7 = 327940000 + (int32_t)(now_ms / 100u);	// moving
	p->lon_e7 = 349890000;
	p->speed_kmh = 50;
	p->course_deg = 90;
	p->fix_ms = now_ms;
	p->sats = 9;
	p->hdop10 = 9;
	p->gsa_mode = 3;
	d->bat_mv = 8000;
	d->bat_pct = 80;
	d->power_count = 3;
	*fr = true;
}
static uint32_t o_send(void *c, uint64_t dst, uint8_t type, const uint8_t *d, size_t n)
{
	(void)c; (void)dst; (void)type; (void)d; (void)n;
	return ++sent;
}
static uint32_t told;
static bool o_result(void *c, uint32_t *tok, bool *ok)
{
	(void)c;
	if (told == sent) return false;
	*tok = told = sent;
	*ok = true;
	return true;
}
static bool batt(void *c, m17l_vd_battery_t *b) { (void)c; memset(b, 0, sizeof *b); return true; }
static bool loc(void *c, m17l_vd_location_t *l) { (void)c; memset(l, 0, sizeof *l); return true; }

static uint32_t hour(const m17l_set_t *s, bool arm)
{
	static m17l_apps_t a;
	m17l_apps_ops_t o;
	memset(&o, 0, sizeof o);
	o.now_ms = o_now;
	o.own = o_own;
	o.packet_result = o_result;
	o.location = loc;
	o.battery = batt;
	o.send_packet = o_send;
	o.context = chan;
	o.rc23_inputs = inputs;
	o.rc23_tx_able = yes;
	o.posrep_tx_ok = yes;
	m17l_apps_init(&a, &o);
	m17l_rcfg_t c = s->report;
	if (arm) c.sharing = M17L_SHARE_DIRECTED;
	int rc = m17l_apps_rc23_set_cfg(&a, &c);
	CHECK(rc == M17L_RCFG_OK);
	if (arm) m17l_apps_rc23_arm(&a, true);
	sent = told = 0;
	for (uint32_t t = 0; t < 3600u * 2u; t++) { now_ms += 500; m17l_apps_poll(&a); }
	return sent;
}

int main(int argc, char **argv)
{
	rs = argc > 1 ? (uint32_t)atoi(argv[1]) | 1u : 1u;
	int n = argc > 2 ? atoi(argv[2]) : 200000, ok = 0, never = 0, runs = 0;
	for (int i = 0; i < n; i++) {
		uint8_t b[M17L_SET_MAX_BYTES];
		size_t len = 6;
		if (i % 3 == 0) {			// a good record with a few bytes changed
			m17l_set_t s;
			m17l_set_defaults(&s);
			s.report.gateway = 1 + rnd() % 1000000u;
			s.report.mode = M17L_RMODE_FIXED;
			s.report.devtel = true;
			s.role = 1;
			len = m17l_set_encode(&s, M17L_SET_VERSION, b, sizeof b) - 4;
			for (unsigned k = rnd() % 3u; k > 0; k--) b[4 + rnd() % (len - 4)] = (uint8_t)rnd();
		} else {
			b[0] = 'M', b[1] = '1', b[2] = '7', b[3] = 'S', b[4] = (uint8_t)(rnd() % 8u);
			while (len < 60 && rnd() % 8u) {
				static const uint8_t t[] = { 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 18, 19, 20, 0x80, 0x81, 0x82, 0x83, 0x84, 0x85, 0xFF };
				uint8_t tag = t[rnd() % sizeof t], l = tag == 8 ? 22 : rnd() % 8u ? 1 : (uint8_t)(rnd() % 7u);
				b[len++] = tag;
				b[len++] = l;
				while (l--) b[len++] = (uint8_t)(rnd() % 3u ? rnd() % 3u : rnd());
			}
		}
		b[5] = (uint8_t)(len - 6);
		uint32_t crc = m17l_crc32(b, len);
		for (int k = 0; k < 4; k++) b[len++] = (uint8_t)(crc >> 8 * k);
		m17l_set_t s;
		memset(&s, 0xA5, sizeof s);
		m17l_set_report_t r = m17l_set_decode(b, len, &s);
		CHECK(s.report.sharing == M17L_SHARE_OFF && m17l_rcfg_check(&s.report) == M17L_RCFG_OK && s.role <= 2 && s.via <= 1);
		if (r.result != M17L_SET_BAD) {
			ok++;
			never += r.ignored != 0;
			if (runs < 60 && (r.ignored || s.report.gateway)) { runs++; CHECK(hour(&s, false) == 0); }
		} else {
			m17l_set_t d;
			m17l_set_defaults(&d);
			CHECK(s.role == d.role && s.report.gateway == d.report.gateway);
		}
		b[rnd() % len] ^= (uint8_t)(1u << rnd() % 8u);		// one bit: never taken
		CHECK(m17l_set_decode(b, len, &s).result == M17L_SET_BAD && s.report.gateway == 0 && s.role == 0);
	}
	// the harness can see a transmission: the same configuration, confirmed by the operator
	m17l_set_t s;
	m17l_set_defaults(&s);
	s.report.gateway = 4242;
	s.report.mode = M17L_RMODE_FIXED;
	uint32_t armed = hour(&s, true);
	CHECK(armed > 0 && hour(&s, false) == 0);
	printf("%d records, %d taken, %d with never-kept tags, %d run for an hour: none sent; confirmed by hand: %u sent\n%d failures\n", n, ok, never, runs, armed, fails);
	CHECK(ok > n / 100 && never > 100 && runs == 60);
	return fails != 0;
}
