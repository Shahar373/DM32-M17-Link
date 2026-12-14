// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Phase 12.1: the station address the on-radio Messages (m17link_apps/m17l_rf_glue.c g_own) and the host TNC
// (core/m17link/m17link_rf.c station()) transmit with, against the real radio core (host, no RTOS).
//
// On the radio the Messages refused every send with "Needs an M17 channel and your callsign" although the debug view
// showed m17.run.call=SHAHAR-1: both bindings read radio_m17_settings(), the session override, which stays empty when
// the callsign comes from Settings > My radio > M17 callsign. legacy_own() below is that old expression, kept here to
// show the failure; the bindings now call m17link_own_station() (m17link/m17link_station.h), checked at the end
// against their source.
#define main radio_core_common_tests
#include "radioCoreTest.c"
#undef main

#include "m17link/m17link_station.h"

// The expression both bindings used before Phase 12.1
static uint64_t legacy_own(uint8_t mode)
{
	radio_m17_settings_t s;
	uint8_t a[M17_ADDR_BYTES];
	uint64_t v = 0;

	radio_m17_settings(&s);
	if (mode != RADIO_MODE_M17 || s.callsign[0] == '\0' || !m17_addr_encode_station(s.callsign, a))
		return 0;
	for (unsigned i = 0; i < M17_ADDR_BYTES; i++)
		v = (v << 8) | a[i];
	return v;
}

static uint64_t encoded(const char *call)
{
	uint8_t a[M17_ADDR_BYTES];
	uint64_t v = 0;

	if (!m17_addr_encode_station(call, a))
		return 0;
	for (unsigned i = 0; i < M17_ADDR_BYTES; i++)
		v = (v << 8) | a[i];
	return v;
}

// What the Messages see (g_own: the UI task's view) and what the host TNC sees (station(): radio_get_view)
static uint64_t messenger_own(void) { return m17link_own_station(sm.view.ch.mode, NULL, NULL); }

static uint64_t host_own(void)
{
	radio_view_t v;

	radio_get_view(&v);
	return m17link_own_station(v.ch.mode, NULL, NULL);
}

static uint8_t why_now(char *call)
{
	uint8_t why = 0xFF;

	(void)m17link_own_station(sm.view.ch.mode, call, &why);
	return why;
}

// Channel 3 is a stored M17 channel (destination ALL), as on the radio
static void setup_m17(const char *record)
{
	setup_codeplug();
	add(3, "M17 S7", 446100000, RADIO_MODE_DMR, false, 2);
	chans[3].kind = CODEPLUG_KIND_M17;
	chans[3].system = 0xFF;
	stored_m17[3] = (m17_chan_t){ 0, true, M17_ADDR_BROADCAST };
	strncpy(m17_record_call, record, sizeof m17_record_call - 1);
	m17_record_call[sizeof m17_record_call - 1] = '\0';
	start();	// a boot: the session settings are empty, as after every power on
	req(RREQ_ZONE_POS, 2);
}

static void set_session_call(const char *call)
{
	radio_m17_settings_t s;

	radio_m17_settings(&s);
	memset(s.callsign, 0, sizeof s.callsign);
	strncpy(s.callsign, call, sizeof s.callsign - 1);
	radio_req_m17_settings(&s);
}

static void test_record_only(const char *call)
{
	radio_m17_settings_t s;
	char got[RADIO_M17_CALL_LEN];

	setup_m17(call);
	CHECK(sm.view.ch.mode == RADIO_MODE_M17 && radio_m17_running());
	radio_m17_settings(&s);
	CHECK(s.callsign[0] == '\0');				// the session override is empty
	CHECK(radio_m17_in_force(&s) && strcmp(s.callsign, call) == 0);	// m17.run.call shows it
	CHECK(legacy_own(sm.view.ch.mode) == 0);		// the old binding: refused on the radio
	CHECK(messenger_own() == encoded(call) && messenger_own() != 0);
	CHECK(host_own() == messenger_own());
	CHECK(why_now(got) == M17LINK_ID_OK && strcmp(got, call) == 0);
}

static void test_session_override(void)
{
	setup_m17("SHAHAR-1");
	set_session_call("SHAHAR");
	CHECK(messenger_own() == encoded("SHAHAR") && host_own() == messenger_own());
	CHECK(legacy_own(sm.view.ch.mode) == encoded("SHAHAR"));	// the only case the old binding handled
	set_session_call("");
	CHECK(messenger_own() == encoded("SHAHAR-1"));
}

static void test_runtime_change_and_reboot(void)
{
	radio_m17_settings_t s;

	setup_m17("SHAHAR");
	CHECK(messenger_own() == encoded("SHAHAR"));
	// Settings > My radio > M17 callsign: the record is written, then the session settings are posted unchanged
	// (ui_svc_storage.c m17_call_job)
	strcpy(m17_record_call, "SHAHAR-1");
	radio_m17_settings(&s);
	radio_req_m17_settings(&s);
	CHECK(messenger_own() == encoded("SHAHAR-1") && host_own() == messenger_own());
	CHECK(legacy_own(sm.view.ch.mode) == 0);
	// A reboot keeps the record and loses the session
	start();
	req(RREQ_ZONE_POS, 2);
	CHECK(radio_m17_running() && messenger_own() == encoded("SHAHAR-1") && host_own() == messenger_own());
}

static void test_refusals(void)
{
	char got[RADIO_M17_CALL_LEN];

	// No callsign anywhere: refused, and the radio refuses TX too (the guard is the core's, unchanged)
	setup_m17("");
	CHECK(radio_m17_running() && messenger_own() == 0 && host_own() == 0);
	CHECK(why_now(got) == M17LINK_ID_NO_CALL && got[0] == '\0');
	req(RREQ_PTT, 1);
	CHECK(sm.view.state == RS_TX_DENIED && sm.view.tx_deny == TXDENY_M17_CALL);
	req(RREQ_PTT, 0);

	// Not a station address: the core drops an invalid session callsign (radio_m17_set_settings) and the broadcast
	// address is not a station (m17_addr_encode_station)
	setup_m17("");
	set_session_call("BAD!CALL");
	CHECK(messenger_own() == 0 && why_now(NULL) == M17LINK_ID_NO_CALL);
	set_session_call("@ALL");	// broadcast (spec 2.2.0 A.3); the debug view shows it as ALL
	CHECK(messenger_own() == 0 && encoded("@ALL") == 0 && why_now(NULL) == M17LINK_ID_NO_CALL);
	set_session_call("#BCAST");	// a hash address is a destination only
	CHECK(messenger_own() == 0 && why_now(NULL) == M17LINK_ID_NO_CALL);

	// An invalid callsign in force (the record loader is the codeplug's and validates; the fake here does not, so
	// this reaches the helper's own check): refused as invalid
	setup_m17("@ALL");
	CHECK(messenger_own() == 0 && host_own() == 0 && why_now(NULL) == M17LINK_ID_INVALID);
	setup_m17("#BCAST");
	CHECK(messenger_own() == 0 && host_own() == 0 && why_now(NULL) == M17LINK_ID_INVALID);
	setup_m17("BAD!CALL");
	CHECK(messenger_own() == 0 && why_now(NULL) == M17LINK_ID_INVALID);

	// Not M17: an FM channel, with a valid record
	setup_m17("SHAHAR-1");
	req(RREQ_ZONE_POS, 0);
	CHECK(sm.view.ch.mode != RADIO_MODE_M17 && !radio_m17_running());
	CHECK(messenger_own() == 0 && host_own() == 0 && why_now(NULL) == M17LINK_ID_NOT_M17);
	// M17 selected while the engine is not running (a stale view across a channel change)
	CHECK(m17link_own_station(RADIO_MODE_M17, got, NULL) == 0);
	uint8_t why = 0xFF;
	(void)m17link_own_station(RADIO_MODE_M17, NULL, &why);
	CHECK(why == M17LINK_ID_ENGINE_OFF);
}

static void test_vfo_and_temp_mode(void)
{
	// The memory channel switched to M17 (temporary mode), and the VFO in M17: same callsign, from the record
	setup_m17("SHAHAR-1");
	req(RREQ_ZONE_POS, 0);
	req(RREQ_MODE, RADIO_MODE_M17);
	CHECK(sm.view.ch.mode == RADIO_MODE_M17 && radio_m17_running());
	CHECK(messenger_own() == encoded("SHAHAR-1") && host_own() == messenger_own() && legacy_own(sm.view.ch.mode) == 0);

	setup_m17("SHAHAR");
	req(RREQ_VFO, 1);
	req(RREQ_MODE, RADIO_MODE_M17);
	CHECK(sm.view.vfo && sm.view.ch.mode == RADIO_MODE_M17 && radio_m17_running());
	CHECK(messenger_own() == encoded("SHAHAR") && host_own() == messenger_own() && legacy_own(sm.view.ch.mode) == 0);
}

// The bindings in the firmware call the helper and no longer read the session settings
#ifndef M17L_SRC_ROOT
#define M17L_SRC_ROOT "../.."
#endif
static void check_binding(const char *path, const char *head)
{
	static char src[64 * 1024];
	FILE *f = fopen(path, "r");
	size_t n = 0;

	CHECK(f != NULL);
	if (f == NULL)
		return;
	n = fread(src, 1, sizeof src - 1, f);
	fclose(f);
	src[n] = '\0';
	const char *b = strstr(src, head);
	CHECK(b != NULL);
	if (b == NULL)
		return;
	const char *e = strstr(b, "\n}\n");
	CHECK(e != NULL);
	if (e == NULL)
		return;
	char body[2048];
	size_t len = (size_t)(e - b) < sizeof body - 1 ? (size_t)(e - b) : sizeof body - 1;
	memcpy(body, b, len);
	body[len] = '\0';
	CHECK(strstr(body, "m17link_own_station(") != NULL);
	CHECK(strstr(body, "radio_m17_settings(") == NULL);
}

int main(void)
{
	test_record_only("SHAHAR-1");
	test_record_only("SHAHAR");
	test_session_override();
	test_runtime_change_and_reboot();
	test_refusals();
	test_vfo_and_temp_mode();
	check_binding(M17L_SRC_ROOT "/m17link_apps/m17l_rf_glue.c", "static uint64_t g_own(void *ctx)");
	check_binding(M17L_SRC_ROOT "/core/m17link/m17link_rf.c",
		"static void station(void *ctx, uint64_t *own, uint8_t *can, uint32_t *generation)");
	printf("# m17lStationTest: %d checks, %s\n", checks, failures ? "FAILED" : "PASSED");
	return failures != 0;
}
