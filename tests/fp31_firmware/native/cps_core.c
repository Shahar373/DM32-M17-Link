// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// The firmware's own codeplug, storage journal and codeplug transfer (CODEPLUG, cps_fast.c) on a simulated data flash with the
// DM-32UV's map and five power levels, for test_cps.py. HOST: nothing here opens a port or knows a radio.
#include <string.h>
#include "cps/cps_fast.h"
#include "cps/cps_openfw.h"
#include "codeplug/codeplug.h"
#include "codeplug/codeplug_kv.h"
#include "codeplug/codeplug_tag.h"
#include "debuglink/debuglink_proto.h"
#include "m17/m17_codeplug.h"
#include "settings/settings.h"
#include "sim/sim_flash.h"
#include "storage/storage.h"

void storage_lock(void) {}
void storage_unlock(void) {}
void storage_quick_lock(void) {}
void storage_quick_unlock(void) {}

static const hal_flash_map_t map = {	// boards/dm32/board.c; test_cps.py compares the numbers
	.settings_addr = 0x711000u, .settings_size = 0x008000u, .journal_addr = 0x719000u,
	.openfw_eeprom = 0x700000u, .openfw_flash = 0x720000u, .openfw_end = 0xF00000u,
	.native_addr = 0xF00000u, .native_size = 0x100000u,
};
// A PROPOSAL, in no image: 256 KB at the end of the unused native area as the transfer's staging area
static const hal_flash_map_t staged_map = {
	.settings_addr = 0x711000u, .settings_size = 0x008000u, .journal_addr = 0x719000u,
	.openfw_eeprom = 0x700000u, .openfw_flash = 0x720000u, .openfw_end = 0xF00000u,
	.native_addr = 0xF00000u, .native_size = 0x0C0000u, .staging_addr = 0xFC0000u, .staging_size = 0x040000u,
};
static band_t bands[] = { { 136000000, 174000000, true }, { 400000000, 480000000, true } };
const board_t board = { .name = "test", .bands = bands, .band_count = 2, .power_count = 5, .power_default = 1, .flash = &sim_flash };

static uint32_t clock_ms;
uint32_t hal_millis(void) { return clock_ms; }
void c_clock(uint32_t ms) { clock_ms = ms; }

// The stock protocol (cps_openfw.c): bytes in, the reply's bytes out
static uint8_t reply[40000];
static size_t reply_n;
static int reboots;
static void io_write(const uint8_t *b, size_t n) { if (reply_n + n <= sizeof reply) { memcpy(reply + reply_n, b, n); reply_n += n; } }
static void io_reboot(bool save) { (void)save; reboots++; }
static const cps_io_t io = { .write = io_write, .reboot = io_reboot };
int c_stock(const uint8_t *b, int n, uint8_t *out)
{
	reply_n = 0;
	cps_feed(b, (size_t)n, clock_ms);
	memcpy(out, reply, reply_n);
	return (int)reply_n;
}

#ifdef GATE	// overlay 3400: the radio's own permission, with the real input guard. The keys are the test's
#include "cps/cps_gate.c"	// here, so that a restart can clear its RAM
#include "input/input.h"
#include "radio/m17link_tx_guard.h"
#include "debuglink/debuglink.h"
static input_source_t source = INPUT_SRC_KEYS;
static uint32_t held;
input_source_t input_last_source(void) { return source; }
uint32_t input_injected_keys(void) { return held; }
void c_key(int host, int hold) { source = host ? INPUT_SRC_HOST : INPUT_SRC_KEYS; held = (uint32_t)hold; m17link_input_seen(host != 0, clock_ms); }
void c_ask(void) { cps_gate_ask(); }
static int job_ch, job_done;
static void a_job(void *ctx) { (void)ctx; job_done = codeplug_delete_channel((uint16_t)job_ch); }
// The menus delete a channel: posted by the UI task, run by the housekeeping task. -1: not taken
int c_menu_delete(int n, int own)
{
	job_ch = n;
	if (!storage_job_post(a_job, own ? CPS_GATE_OWN : NULL)) {
		return -1;
	}
	storage_job_poll();
	return job_done;
}
int c_open(void) { return cps_gate_open(); }
void c_close(void) { cps_gate_close(); }
void c_gate(uint32_t v[5]) { cps_gate_view_t g; cps_gate_view(&g); v[0] = g.left_s; v[1] = g.wrote; v[2] = g.busy; v[3] = g.last; v[4] = g.refused; }
int c_cpkv(const uint8_t *req, int n, uint8_t *out) { return (int)debuglink_cmd_cpkv(req, (uint16_t)n, out, DL_REPLY_MAX); }
#endif

// 0: a restart. 1, 2: a new flash without, with the staging area. 3: a restart into a firmware without it. 4: a restart whose power is cut again (c_cut).
// 5: a restart back into a firmware with it
void c_boot(int fresh)
{
	if (fresh == 1 || fresh == 2) {
		sim_flash_free();
		sim_flash_create(0x1000000u, fresh == 2 ? &staged_map : &map);
	}
	if (fresh == 3) {
		sim_flash.map = &map;	// the same flash under a firmware without a staging area
	} else if (fresh == 5) {
		sim_flash.map = &staged_map;	// and back
	}
	if (fresh != 4) {
		sim_flash_power_on();
	}
	storage_buffer_release();	// RAM starts over
#ifdef GATE
	memset((void *)&g, 0, sizeof g);
#endif
	storage_init();
	cps_fast_resume();
	settings_init();
	codeplug_init();
	cps_init(&io);
}

uint8_t *c_flash(void) { return sim_flash_data; }
uint32_t c_units(void) { return sim_flash_units(); }
void c_cut(uint32_t units) { sim_flash_power_on(); sim_flash_cut_after(units); }
void c_bad(uint32_t addr, uint32_t len, int reading) { (reading ? sim_flash_bad_read : sim_flash_bad_range)(addr, len); }
int c_is_cut(void) { return sim_flash_is_cut(); }

int c_cmd(const uint8_t *req, int len, uint8_t *out, uint32_t now) { return (int)cps_fast_cmd(req, (uint16_t)len, out, DL_REPLY_MAX, now); }
void c_tick(uint32_t now) { cps_fast_tick(now); }
int c_buffer(int take)
{
	if (!take) {
		storage_buffer_release();
		return 1;
	}
	return storage_buffer_acquire() != NULL;
}

int c_source(void) { return codeplug_source(); }
int c_foreign(void) { return codeplug_foreign(); }
int c_name_ok(const uint8_t *name) { bool e; return name_field_ok(name, CODEPLUG_NAME_LEN, &e) && !e; }

int c_set_channel(int n, const char *name, uint32_t rx, uint32_t tx, int dmr, int power, int rx_only, int bw25)
{
	channel_t c;
	memset(&c, 0, sizeof c);
	strncpy(c.name, name, CODEPLUG_NAME_LEN);
	c.rx_hz = rx;
	c.tx_hz = tx;
	c.mode = dmr ? RADIO_MODE_DMR : RADIO_MODE_FM;
	c.bw = bw25 ? RADIO_BW_25K : RADIO_BW_12K5;
	c.power = (uint8_t)power;
	c.rx_only = rx_only != 0;
	c.color_code = 1;
	c.timeslot = 1;
	return codeplug_set_channel((uint16_t)n, &c);
}

int c_delete(int n) { return codeplug_delete_channel((uint16_t)n); }

int c_set_m17(int n, const char *name, uint32_t hz, int power, int can, const char *dst)
{
	channel_t c;
	m17_chan_t m = { .can = (uint8_t)can, .can_squelch = true };
	memset(&c, 0, sizeof c);
	strncpy(c.name, name, CODEPLUG_NAME_LEN);
	c.rx_hz = c.tx_hz = hz;
	c.power = (uint8_t)power;
	return m17_dst_parse(dst, &m.dst) && m17_chan_store((uint16_t)n, &c, &m);
}

// v: rx, tx, mode, bw, power, rx only, kind, CAN, destination high and low
int c_channel(int n, char name[17], uint32_t v[10])
{
	channel_t c;
	m17_chan_t m = { 0 };
	if (!codeplug_channel((uint16_t)n, &c)) {
		return 0;
	}
	(void)m17_chan_load((uint16_t)n, &c, &m);
	memcpy(name, c.name, 17);
	const uint32_t x[10] = { c.rx_hz, c.tx_hz, c.mode, c.bw, c.power, c.rx_only, c.kind, m.can, (uint32_t)(m.dst >> 32), (uint32_t)m.dst };
	memcpy(v, x, sizeof x);
	return 1;
}

int c_tones(int n, uint32_t v[4])
{
	channel_t c;
	if (!codeplug_channel((uint16_t)n, &c)) {
		return 0;
	}
	v[0] = c.rx_tone.type; v[1] = c.rx_tone.value; v[2] = c.tx_tone.type; v[3] = c.tx_tone.value;
	return 1;
}

int c_set_zone(int i, const char *name, const uint16_t *ch, int n)
{
	zone_t z;
	memset(&z, 0, sizeof z);
	strncpy(z.name, name, CODEPLUG_NAME_LEN);
	z.count = (uint16_t)n;
	memcpy(z.channels, ch, 2u * (unsigned)n);
	return codeplug_set_zone((uint16_t)i, &z);
}

int c_zone(int i, char name[17], uint16_t ch[80])
{
	zone_t z;
	if (!codeplug_zones_stored() || i >= codeplug_zone_count() || !codeplug_zone((uint16_t)i, &z)) {
		return -1;
	}
	memcpy(name, z.name, 17);
	memcpy(ch, z.channels, sizeof z.channels);
	return z.count;
}

int c_zone_capacity(void) { return codeplug_zone_capacity(); }

int c_set_contact(int i, const char *name, int type, uint32_t id, int id_lo)
{
	contact_t c;
	memset(&c, 0, sizeof c);
	strncpy(c.name, name, CODEPLUG_NAME_LEN);
	c.type = (uint8_t)type;
	c.id = id;
	c.id_lo = (uint16_t)id_lo;
	return codeplug_set_contact((uint16_t)i, &c);
}

int c_call(const char *call) { return m17_callsign_store(call); }
int c_ident(uint32_t dmr_id, const char *name) { return codeplug_set_dmr_id(dmr_id) && codeplug_set_radio_name(name); }
int c_kv(int key, const uint8_t *v, int len) { return codeplug_kv_set((uint16_t)key, v, (uint16_t)len); }
int c_set_list(int i, const char *name, const uint16_t *c, int n)
{
	listen_list_t l;
	memset(&l, 0, sizeof l);
	strncpy(l.name, name, CODEPLUG_NAME_LEN);
	l.count = (uint8_t)n;
	memcpy(l.contacts, c, 2u * (unsigned)n);
	return codeplug_set_listen_list((uint16_t)i, &l);
}
