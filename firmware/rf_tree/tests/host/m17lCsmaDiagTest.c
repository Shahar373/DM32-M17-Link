// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Phase 12.2: the read-only channel access record of the last M17 message request (radio/m17link_csma_diag.h),
// against the real radio core, M17 adapter and the existing fake receiver (m17MessageRadioTest.c's harness, host, no
// RTOS). It checks that the record describes the request that just completed and counts each busy condition on its
// own. That it changes no decision is checked by running the upstream message tests with it built in.
//
// The VHF observation on the operator's DM32 (idle RSSI about -78/-79 dBm, noise about 104-106, tx_result=2) is
// modelled by the fake receiver's readings only. Nothing here claims the radio's readings are right or wrong.
#define main radio_core_common_tests
#include "radioCoreTest.c"
#undef main

// The packet helpers of tests/host/m17MessageRadioTest.c (RadioFoundry, MIT), unchanged. That file's own tests run
// with the record built in as m17MessageRadioDiagTest (tests/host/Makefile, overlay 0309)
static radio_m17_msg_tx_request_t message;
static uint64_t next_serial;
static uint64_t completed_serial;
static uint8_t completed_reason;
static unsigned completions;

static void packet_complete(uint64_t serial, uint8_t reason)
{
	CHECK(!hw.keyed && sm.m17_msg.request == NULL);
	completed_serial = serial;
	completed_reason = reason;
	completions++;
	memset(&message, 0, sizeof message);	// the mailbox can be reused immediately
}

static void packet_submit(uint64_t dst, uint32_t generation)
{
	message = (radio_m17_msg_tx_request_t){
		.serial = ++next_serial, .destination = dst, .generation = generation, .length = 2, .text = "hi",
	};
	completions = 0;
	radio_sm_m17_msg_accept(&sm, &message, packet_complete, now);
}

static void packet_result(uint8_t reason)
{
	CHECK(completions == 1 && completed_serial == next_serial && completed_reason == reason);
}

static void packet_poll(uint32_t delta)
{
	now += delta;
	sm.m17_msg_rng = 64;	// xorshift32 yields a winning byte of 1 at a due slot
	radio_sm_poll(&sm, now);
	CHECK(!hw.keyed);	// the poll may grant a slot, but never keys
}

static void packet_tick(uint32_t delta)
{
	now += delta;
	radio_sm_tick(&sm, now);
}

static void packet_setup(void)
{
	setup_m17_talk_to();
	CHECK(sm.view.ch.mode == RADIO_MODE_M17 && radio_m17_running());
}

static void packet_ready(void)
{
	packet_poll(50);
	packet_poll(RADIO_POLL_MS);
	packet_poll(RADIO_POLL_MS);
	CHECK(completions == 0);
}

static void packet_start(void)
{
	packet_submit(m17_destination("INFO"), sm.view.m17_selected.generation);
	packet_ready();
	packet_tick(5);
	CHECK(hw.keyed && fair[0].on && sm.view.state == RS_TX && completions == 0);
}

static void packet_provider_done(uint8_t why, bool underrun)
{
	fake_air_t *p = &fair[0];
	CHECK(hw.keyed && p->on);
	air_ev(p, AIR_EV_TX_STARTED, NULL);
	if (underrun)
		air_ev(p, AIR_EV_TX_UNDERRUN, NULL);
	if (why == AIR_TX_END_DRAINED) {
		bool last = false;
		for (unsigned i = 0; i < 16 && p->qn != 0; i++) {
			last = (p->q[0].flags & AIR_TX_LAST) != 0;
			memmove(p->q, p->q + 1, (size_t)(--p->qn) * sizeof(p->q[0]));
			if (last)
				break;
			air_ev(p, AIR_EV_TX_SPACE, NULL);
		}
		CHECK(last && p->qn == 0);
	}
	p->on = false;
	p->qn = 0;
	const air_event_t end = { .kind = AIR_EV_TX_DONE, .arg = why };
	p->cb(&end, p->ctx);
	CHECK(completions == 0 && hw.keyed);
	packet_tick(1);
}


#include "radio/m17link_csma_diag.h"
#include "debuglink/dl_fmt.h"

static m17l_csma_diag_t d;

static void snap(void)
{
	CHECK(m17l_csma_diag_get(&d));
	CHECK((d.seq & 1u) == 0);
}

// One request on an idle channel with the given readings, polled and ticked until it completes (or 7 s pass)
static void run_request(int16_t rssi, uint8_t noise, bool carrier)
{
	packet_setup();
	packet_submit(m17_destination("INFO"), sm.view.m17_selected.generation);
	hw.st.rssi_dbm = rssi;
	hw.st.noise = noise;
	hw.st.carrier = carrier;
	for (unsigned i = 0; i < 350 && completions == 0 && !hw.keyed; i++) {
		packet_poll(RADIO_POLL_MS);
		packet_tick(RADIO_TICK_MS);
	}
	if (hw.keyed)
		packet_provider_done(AIR_TX_END_DRAINED, false);
	hw.st.carrier = false;
}

static void test_reason_values(void)
{
	// m17link_csma_diag.c repeats these two; the view's names follow the enum's order
	CHECK(RADIO_M17_MSG_TX_SENT == 1 && RADIO_M17_MSG_TX_BUSY == 2 && RADIO_M17_MSG_TX_CONTEXT == 3 &&
	      RADIO_M17_MSG_TX_GUARD == 4 && RADIO_M17_MSG_TX_ADDRESS == 5 && RADIO_M17_MSG_TX_FIT == 6 &&
	      RADIO_M17_MSG_TX_REFUSED == 7 && RADIO_M17_MSG_TX_FAILED == 8 && RADIO_M17_MSG_TX_TIMEOUT == 9);
}

// The operator's VHF readings in the fake: -78 dBm and noise 105, no carrier. The access test reads RSSI above
// -100 dBm as a signal: busy after the 5 s wait, and the record names RSSI as the only condition
static void test_rssi_above_line(void)
{
	run_request(-78, 105, false);
	packet_result(RADIO_M17_MSG_TX_BUSY);
	snap();
	CHECK(d.serial == next_serial && d.state == M17L_CSMA_DONE && d.result == RADIO_M17_MSG_TX_BUSY);
	CHECK(d.why == M17L_CSMA_WHY_ONLY_RSSI);
	CHECK(strcmp(m17l_csma_diag_why_name(d.why), "rssi_above_line") == 0);
	CHECK(d.samples > 40 && d.busy == d.samples && d.clear == 0 && d.grants == 0);
	CHECK(d.n_rssi_busy == d.samples && d.alone[6] + d.n_settle == d.samples && d.n_settle <= 2);
	CHECK(d.n_noise_open == 0 && d.n_carrier == 0 && d.n_locked == 0 && d.n_noise_bad == 0 && d.n_rssi_bad == 0);
	CHECK(d.rssi_min == -78 && d.rssi_max == -78 && d.rssi_line == -100);
	CHECK(d.noise_min == 105 && d.noise_max == 105 && d.noise_line == radio_squelch_open_below(RADIO_SQUELCH_DEFAULT));
	CHECK(d.end_ms - d.start_ms >= 5000 && d.end_ms - d.start_ms < 5200);
	CHECK(d.gap_max_ms == RADIO_POLL_MS + RADIO_TICK_MS && d.gap_resets == 0);
}

// The UHF readings the operator reported (-110 dBm): clear, a grant, sent
static void test_clear_channel_sent(void)
{
	run_request(-110, 105, false);
	packet_result(RADIO_M17_MSG_TX_SENT);
	snap();
	CHECK(d.serial == next_serial && d.state == M17L_CSMA_DONE && d.result == RADIO_M17_MSG_TX_SENT);
	CHECK(d.why == M17L_CSMA_WHY_SENT && d.grants >= 1 && d.clear >= 1 && d.busy == d.n_settle && d.busy <= 2);
	CHECK(d.rssi_max == -110);
}

// One dB either side of the line decides; the record shows the reading and the line
static void test_line_edges(void)
{
	run_request(-100, 105, false);		// at the line: not above, clear
	packet_result(RADIO_M17_MSG_TX_SENT);
	run_request(-99, 105, false);		// above the line
	packet_result(RADIO_M17_MSG_TX_BUSY);
	snap();
	CHECK(d.why == M17L_CSMA_WHY_ONLY_RSSI && d.rssi_max == -99);
}

// Overlapping conditions: carrier and RSSI in the same samples are both counted, and neither is named alone
static void test_overlap(void)
{
	run_request(-78, 105, true);
	packet_result(RADIO_M17_MSG_TX_BUSY);
	snap();
	CHECK(d.n_carrier == d.busy && d.n_rssi_busy == d.busy && d.alone[6] == 0 && d.alone[4] == 0);
	CHECK(d.why == M17L_CSMA_WHY_MIXED);

	// A strong signal by the noise reading only (RSSI under the line): only_noise_open
	run_request(-110, 20, false);
	packet_result(RADIO_M17_MSG_TX_BUSY);
	snap();
	CHECK(d.why == M17L_CSMA_WHY_ONLY_NOISE && d.n_noise_open == d.busy && d.noise_min == 20);

	// Invalid readings (no noise value, RSSI 0)
	run_request(0, UINT8_MAX, false);
	packet_result(RADIO_M17_MSG_TX_BUSY);
	snap();
	CHECK(d.why == M17L_CSMA_WHY_ONLY_INVALID && d.n_noise_bad == d.busy && d.n_rssi_bad == d.busy);
	CHECK(d.rssi_max == INT16_MIN && d.noise_max == 0);	// no valid reading kept
}

// Busy then clear in one request: both counted; the access test grants once the channel clears
static void test_busy_then_clear(void)
{
	packet_setup();
	packet_submit(m17_destination("INFO"), sm.view.m17_selected.generation);
	hw.st.noise = 105;
	hw.st.rssi_dbm = -78;
	for (unsigned i = 0; i < 20; i++) {
		packet_poll(RADIO_POLL_MS);
		packet_tick(RADIO_TICK_MS);
	}
	CHECK(completions == 0 && !hw.keyed);
	hw.st.rssi_dbm = -110;
	for (unsigned i = 0; i < 200 && !hw.keyed; i++) {
		packet_poll(RADIO_POLL_MS);
		packet_tick(RADIO_TICK_MS);
	}
	CHECK(hw.keyed);
	snap();
	CHECK(d.state == M17L_CSMA_SENDING && d.busy == 20 && d.clear >= 1 && d.grants == 1);
	CHECK(d.rssi_min == -110 && d.rssi_max == -78 && (d.first_busy & M17L_CSMA_F_RSSI_BUSY) != 0);
	packet_provider_done(AIR_TX_END_DRAINED, false);
	packet_result(RADIO_M17_MSG_TX_SENT);
	snap();
	CHECK(d.state == M17L_CSMA_DONE && d.why == M17L_CSMA_WHY_SENT);
}

// A gap between status samples restarts the access test; the record counts it and keeps the largest gap
static void test_gap(void)
{
	packet_setup();
	packet_submit(m17_destination("INFO"), sm.view.m17_selected.generation);
	hw.st.noise = 105;
	hw.st.rssi_dbm = -78;
	packet_poll(RADIO_POLL_MS);
	packet_poll(RADIO_POLL_MS);
	packet_poll(3u * RADIO_POLL_MS + 7);
	snap();
	CHECK(d.gap_resets == 1 && d.gap_max_ms == 3u * RADIO_POLL_MS + 7 && d.samples == 3);
	packet_tick(6000);
	packet_result(RADIO_M17_MSG_TX_BUSY);
	snap();
	CHECK(d.state == M17L_CSMA_DONE && d.why == M17L_CSMA_WHY_ONLY_RSSI);
}

// Refused before any wait: no samples, and the record still belongs to that request
static void test_refused_at_once(void)
{
	packet_setup();
	uint64_t before = next_serial;
	packet_submit(0, sm.view.m17_selected.generation);	// no destination
	packet_result(RADIO_M17_MSG_TX_ADDRESS);
	snap();
	CHECK(d.serial == before + 1 && d.state == M17L_CSMA_DONE && d.result == RADIO_M17_MSG_TX_ADDRESS);
	CHECK(d.samples == 0 && d.why == M17L_CSMA_WHY_NOT_WAITED);

	packet_submit(m17_destination("INFO"), sm.view.m17_selected.generation + 1);	// stale generation
	packet_result(RADIO_M17_MSG_TX_CONTEXT);
	snap();
	CHECK(d.serial == next_serial && d.result == RADIO_M17_MSG_TX_CONTEXT && d.why == M17L_CSMA_WHY_NOT_WAITED);
}

// A new request clears every counter of the previous one in the same write; a late completion of an older serial
// never closes or relabels the current record
static void test_no_stale_attribution(void)
{
	run_request(-78, 105, false);
	packet_result(RADIO_M17_MSG_TX_BUSY);
	snap();
	uint64_t old = d.serial;
	uint32_t reqs = d.requests;
	CHECK(d.samples > 0);

	packet_setup();
	packet_submit(m17_destination("INFO"), sm.view.m17_selected.generation);
	snap();
	CHECK(d.serial == old + 1 && d.requests == reqs + 1 && d.state == M17L_CSMA_WAIT);
	CHECK(d.samples == 0 && d.busy == 0 && d.clear == 0 && d.n_rssi_busy == 0 && d.grants == 0 && d.result == 0);
	CHECK(d.why == M17L_CSMA_WHY_NONE && d.rssi_max == INT16_MIN);

	m17l_csma_diag_end(old, RADIO_M17_MSG_TX_SENT, now);		// a completion for the previous serial
	snap();
	CHECK(d.serial == old + 1 && d.state == M17L_CSMA_WAIT && d.result == 0);

	hw.st.rssi_dbm = -110;
	hw.st.noise = 105;
	for (unsigned i = 0; i < 200 && !hw.keyed; i++) {
		packet_poll(RADIO_POLL_MS);
		packet_tick(RADIO_TICK_MS);
	}
	packet_provider_done(AIR_TX_END_DRAINED, false);
	packet_result(RADIO_M17_MSG_TX_SENT);
	snap();
	CHECK(d.serial == old + 1 && d.why == M17L_CSMA_WHY_SENT);
	m17l_csma_diag_end(d.serial, RADIO_M17_MSG_TX_BUSY, now);	// a second completion: ignored
	snap();
	CHECK(d.result == RADIO_M17_MSG_TX_SENT);
}

// The classification alone, for the cases the radio core cannot easily reach here
static void test_classify(void)
{
	m17l_csma_diag_t r;
	memset(&r, 0, sizeof r);
	CHECK(m17l_csma_diag_classify(&r, RADIO_M17_MSG_TX_BUSY) == M17L_CSMA_WHY_NO_SAMPLES);
	r.samples = 10;
	r.clear = 10;
	CHECK(m17l_csma_diag_classify(&r, RADIO_M17_MSG_TX_BUSY) == M17L_CSMA_WHY_CLEAR_NO_GRANT);
	r.grants = 1;
	CHECK(m17l_csma_diag_classify(&r, RADIO_M17_MSG_TX_BUSY) == M17L_CSMA_WHY_GRANT_LOST);
	CHECK(m17l_csma_diag_classify(&r, RADIO_M17_MSG_TX_REFUSED) == M17L_CSMA_WHY_AFTER_GRANT);
	r.grants = 0;
	r.clear = 3;
	r.busy = 7;
	CHECK(m17l_csma_diag_classify(&r, RADIO_M17_MSG_TX_BUSY) == M17L_CSMA_WHY_MIXED);
	r.clear = 0;
	r.busy = 10;
	r.alone[7] = 9;
	r.n_locked = 10;
	r.n_settle = 1;		// the lock in every sample, the settle time in the first one: still the lock
	CHECK(m17l_csma_diag_classify(&r, RADIO_M17_MSG_TX_BUSY) == M17L_CSMA_WHY_ONLY_LOCKED);
	r.n_carrier = 1;	// one more condition in one sample: mixed
	CHECK(m17l_csma_diag_classify(&r, RADIO_M17_MSG_TX_BUSY) == M17L_CSMA_WHY_MIXED);
	r.n_carrier = 0;
	r.alone[7] = 0;
	r.n_locked = 0;
	r.alone[1] = 10;
	r.n_settle = 10;
	CHECK(m17l_csma_diag_classify(&r, RADIO_M17_MSG_TX_BUSY) == M17L_CSMA_WHY_ONLY_SETTLE);
	CHECK(strcmp(m17l_csma_diag_why_name(200), "unknown") == 0);
	CHECK(strcmp(m17l_csma_diag_state_name(M17L_CSMA_DONE), "done") == 0);
}

// The view section: every key, one reply
static void test_view(void)
{
	char buf[1024];
	dl_text_t t;

	run_request(-78, 105, false);
	dl_text_init(&t, buf, sizeof buf - 1);
	m17link_csma_view(&t);
	buf[t.len] = '\0';
	CHECK(!t.full && t.len < 1000);
	static const char *const keys[] = {
		"m17_csma.built=1\n", "m17_csma.consistent=1\n", "m17_csma.kind=message\n", "m17_csma.state=done\n",
		"m17_csma.result=busy\n", "m17_csma.why=rssi_above_line\n", "m17_csma.rssi_min=-78\n",
		"m17_csma.rssi_line=-100\n", "m17_csma.noise_max=105\n", "m17_csma.grants=0\n", "m17_csma.clear=0\n",
		"m17_csma.n_rssi_busy=", "m17_csma.alone_rssi=", "m17_csma.gap_max_ms=", "m17_csma.elapsed_ms=",
		"m17_csma.slot_serial=", "m17_csma.slot_matches=",
	};
	for (unsigned i = 0; i < sizeof keys / sizeof keys[0]; i++) {
		bool found = strstr(buf, keys[i]) != NULL;
		CHECK(found);
		if (!found)
			printf("missing %s in:\n%s\n", keys[i], buf);
	}
	char want[40];
	snprintf(want, sizeof want, "m17_csma.serial=%lu\n", (unsigned long)(uint32_t)next_serial);
	CHECK(strstr(buf, want) != NULL);
	printf("# view section m17_csma: %zu bytes\n", t.len);
	if (getenv("M17L_CSMA_DUMP") != NULL)	// the fixture of tests/tools/test_m17_packet_report.py
		fputs(buf, stdout);
}

int main(void)
{
	(void)packet_start;	// (one of the copied helpers this test does not need)
	test_reason_values();
	test_rssi_above_line();
	test_clear_channel_sent();
	test_line_edges();
	test_overlap();
	test_busy_then_clear();
	test_gap();
	test_refused_at_once();
	test_no_stale_attribution();
	test_classify();
	test_view();
	printf("# m17lCsmaDiagTest: %d checks, %s\n", checks, failures ? "FAILED" : "PASSED");
	return failures != 0;
}
