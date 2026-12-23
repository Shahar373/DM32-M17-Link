// SPDX-License-Identifier: MIT
// FP3 review, HOST and SIMULATION: random operation of the REAL radio core and M17 engine (core/radio/radio_sm.c, radio_m17.c) on RadioFoundry's
// fake board. PTT, packets, host streams, carrier, TX inhibit, channel change, a transmitter that refuses to key, a cancelled host stream.
//   ptt_fuzz fuzz SEED STEPS   random; prints one line of counts, exit 1 with a broken rule
//   ptt_fuzz late MS           a host packet waits behind a carrier; the host is gone after 100 ms; the carrier ends at MS. Prints when it keyed
//   ptt_fuzz ptt               edge cases of the PTT key against a packet, printed
#include "m17_message_radio_no_main.h"	// tests/host/m17MessageRadioTest.c with its main() renamed (test_ptt.py makes it)
#include <stdlib.h>

static uint32_t rs = 1;
static uint32_t rnd(uint32_t n) { rs ^= rs << 13; rs ^= rs >> 17; rs ^= rs << 5; return n ? rs % n : rs; }
static unsigned broken;
static const char *step_name = "start";
#define RULE(c) do { if (!(c)) { if (broken++ < 10) printf("RULE %s at %u ms after %s (state %d deny %d ptt %d phase %d keyed %d on %d)\n", #c, (unsigned)now, step_name, sm.view.state, sm.view.tx_deny, sm.ptt, sm.m17_msg.phase, hw.keyed, fair[0].on); } } while (0)

static bool ptt, pending;
static uint64_t pend_serial;
static unsigned sent, refused, submitted, twice, keyups, voice_ups;
static uint32_t cause_ms, inhibit_ms, key_ms;
static bool was_keyed, packet_air;	// packet_air: the transmission is the pending packet (or host stream), not voice
static unsigned inhibited_voice;	// voice that went on for more than 0.7 s after TX inhibit was set

static void done(uint64_t serial, uint8_t reason)
{
	RULE(!hw.keyed || !packet_air);	// a packet on the air is given back only with the transmitter off (a refused one may meet voice)
	RULE(pending && serial == pend_serial);	// once for each, in order
	if (!pending)
		twice++;
	pending = false;
	if (reason == RADIO_M17_MSG_TX_SENT)
		sent++;
	else
		refused++;
	memset(&message, 0, sizeof message);
}

static void watch(uint32_t ms)
{
	for (uint32_t t = 0; t <= ms; t += 5) {
		if (t != 0)
			run(5);			// first a look at what the last request did
		bool cause = ptt || pending || sm.roger_ms != 0;
		if (cause)
			cause_ms = now;
		if (!sm.set.tx_inhibit)
			inhibit_ms = now;
		if (hw.keyed && !was_keyed) {
			keyups++;
			key_ms = now;
			voice_ups += ptt;
			RULE(cause);				// nobody asked for this
			RULE(!sm.set.tx_inhibit);
		}
		was_keyed = hw.keyed;
		bool p = hw.keyed && sm.m17_msg.phase != 0;
		if (packet_air && hw.keyed && !p) {	// PTT was held through the packet: voice follows at once
			voice_ups++;
			key_ms = now;
		}
		packet_air = p;
		if (hw.keyed) {
			RULE(now - cause_ms <= 700);		// the last frame and the end of the transmission
			if (!packet_air)
				inhibited_voice += now - inhibit_ms == 705;
			else
				RULE(now - inhibit_ms <= 700);	// TX inhibit set while a packet is on the air
			RULE(sm.view.tot_s == 0 || now - key_ms <= sm.view.tot_s * 1000u + 700u);
		}
		RULE(fair[0].keyed_violations == 0);
		RULE(!(fair[0].on && !hw.keyed));
	}
}

static void submit(void)
{
	bool stream = rnd(4) == 0;
	if (pending)
		return;
	if (stream && radio_m17_host_stream_busy())
		return;
	message = (radio_m17_msg_tx_request_t){ .serial = ++next_serial, .destination = m17_destination("INFO"),
		.generation = sm.view.m17_selected.generation - (rnd(10) == 0), .length = 2, .text = "hi", .type = 5 };
	if (stream) {
		radio_m17_host_stream_open();
		message.type = 0;
		message.length = 0;
		message.stream_data = 1;
		unsigned n = 1 + rnd(3);
		for (unsigned i = 0; i < n; i++)
			radio_m17_host_stream_push((const uint8_t[16]){ 1 }, i + 1 == n && rnd(3) != 0);
	}
	pend_serial = message.serial;
	pending = true;
	submitted++;
	radio_sm_m17_msg_accept(&sm, &message, done, now);
}

static int fuzz(uint32_t seed, unsigned steps)
{
	rs = seed * 2654435761u + 1u;
	packet_setup();
	aud.feed = true;
	sm.view.tot_s = 15;
	for (unsigned i = 0; i < steps; i++) {
		switch (rnd(14)) {
		case 0: case 1: step_name = "PTT down"; ptt = true; req(RREQ_PTT, 1); break;
		case 2: case 3: case 4: step_name = "PTT up"; ptt = false; req(RREQ_PTT, 0); break;
		case 5: case 6: case 7: step_name = "submit"; submit(); break;
		case 8: step_name = "carrier"; rx_signal(120, true); hw.st.carrier = rnd(2); break;
		case 9: step_name = "inhibit"; sm.set.tx_inhibit = rnd(3) == 0; break;
		case 10: step_name = "channel"; if (!ptt) req(RREQ_ZONE_POS, 2 + (int32_t)rnd(2) * 3); break;
		case 11: step_name = "no transmitter"; tx_fail = rnd(4) == 0; break;
		case 12: step_name = "stream cancel"; radio_m17_host_stream_cancel(); break;
		case 13: step_name = "carrier off"; hw.st.carrier = false; tx_fail = false; break;
		}
		watch(rnd(3) != 0 ? 5u * rnd(rnd(6) == 0 ? 1200 : 60) : 0);
	}
	step_name = "release";
	ptt = false;
	req(RREQ_PTT, 0);
	hw.st.carrier = false; tx_fail = false; sm.set.tx_inhibit = false;
	watch(16000);
	RULE(!pending && !hw.keyed && sm.view.state == RS_IDLE && sm.m17_msg.phase == 0);
	RULE(radio_m17_running() && !radio_m17_host_stream_busy());
	unsigned before = sent;
	step_name = "a last packet";
	for (unsigned i = 0; i < 5 && sent == before; i++) {	// (a lost draw or noise that looks like a call may cost one)
		message = (radio_m17_msg_tx_request_t){ .serial = ++next_serial, .destination = m17_destination("INFO"),
			.generation = sm.view.m17_selected.generation, .length = 2, .text = "hi", .type = 5 };
		pend_serial = message.serial; pending = true; submitted++;
		radio_sm_m17_msg_accept(&sm, &message, done, now);
		watch(8000);
	}
	RULE(sent == before + 1);
	RULE(submitted == sent + refused);
	printf("%s submitted=%u sent=%u refused=%u keyups=%u voice=%u inhibited_voice=%u rules_broken=%u\n", broken ? "BAD" : "ok", submitted, sent, refused, keyups, voice_ups, inhibited_voice, broken);
	return broken != 0;
}

static int late(uint32_t ms)
{
	packet_setup();
	packet_submit(m17_destination("INFO"), sm.view.m17_selected.generation);
	rx_signal(120, true);
	uint32_t t0 = now;
	for (; now - t0 < 8000 && completions == 0; ) {
		hw.st.carrier = now - t0 < ms;
		run(5);
		if (hw.keyed) {
			printf("keyed at %u ms\n", (unsigned)(now - t0));
			return 0;
		}
	}
	printf("not keyed, reason %u at %u ms\n", completed_reason, (unsigned)(now - t0));
	return 0;
}

static int ptt_cases(void)
{
	// pressed and let go again while a packet is on the air: no voice afterwards
	packet_setup();
	aud.feed = true;
	packet_start();
	req(RREQ_PTT, 1); run(20); req(RREQ_PTT, 0);
	unsigned begins = fair[0].begins;
	run(4000);
	printf("tap during a packet: packet reason %u, transmissions after it %u, keyed %d\n", completed_reason, (unsigned)fair[0].begins - begins, hw.keyed);
	// held through the packet: voice begins on its own, and ends with the key
	packet_setup();
	packet_start();
	begins = fair[0].begins;
	req(RREQ_PTT, 1);
	uint32_t t0 = now, gap = 0;
	while (completions == 0 && now - t0 < 4000) run(5);
	t0 = now;
	while (!hw.keyed && now - t0 < 4000) run(5);
	gap = now - t0;
	run(1000);
	bool talking = hw.keyed;
	req(RREQ_PTT, 0);
	t0 = now;
	while (hw.keyed && now - t0 < 4000) run(5);
	printf("held through a packet: voice %d, %u ms after the packet, off %u ms after release\n", talking, (unsigned)gap, (unsigned)(now - t0));
	// a waiting packet when PTT goes down: refused at once, and not sent after the voice
	packet_setup();
	packet_submit(m17_destination("INFO"), sm.view.m17_selected.generation);
	req(RREQ_PTT, 1);
	unsigned r = completed_reason, c = completions;
	run(1000); req(RREQ_PTT, 0); run(1000);
	bool later = keyed_within(8000);
	printf("PTT against a waiting packet: completions %u reason %u, anything sent later %d\n", c, r, later);
	return failures != 0;
}

#if CONFIG_M17LINK_HD_RX
#include "m17hd/m17hd_voice.h"
uint32_t hal_micros(void) { return now * 1000u; }
uint8_t debuglink_m17_bench_run(void) { return 0; }	// the codec bench is not part of this
bool debuglink_m17_bench_armed(void) { return false; }
bool debuglink_m17_bench_audio(void *dec, void *enc, void *scratch, int16_t *pcm) { (void)dec; (void)enc; (void)scratch; (void)pcm; return false; }
// A decoded HD call as the receiver hands it on (m17hd_voice_hooks), then a decoded M17 call: is each heard? With PTT = 1 the operator
// talks into the HD call for 0.6 s
static bool hd_call(unsigned pairs, unsigned at, bool press)
{
	const m17hd_hooks_t *h = m17hd_voice_hooks();
	const m17hd_id_t id = { 0 };
	const uint8_t v[2][M17HD_IMBE_BYTES] = { { 0 } };
	uint32_t f0 = m17hd_voice_stats()->frames;
	bool on_air = false;
	h->start(&id, false, NULL);
	for (unsigned i = 0; i < pairs; i++) {
		if (press && i == at) req(RREQ_PTT, 1);
		if (press && i == at + 15) req(RREQ_PTT, 0);
		h->voice(v, NULL);
		run(40);
		on_air |= hw.keyed;
	}
	h->end(0, NULL);
	run(3000);
	printf("  HD call: %u of %u frames played, transmitted %d, HD still holds the audio %d, block %s\n",
	       (unsigned)(m17hd_voice_stats()->frames - f0), 2 * pairs, on_air, m17hd_voice_streaming(),
	       aud.cb == m17hd_voice_block ? "HD" : "other");
	return m17hd_voice_streaming();
}

static int hd_ptt(bool press)
{
	packet_setup();
	aud.feed = true;
	hd_call(50, 10, press);
	bool stuck = hd_call(50, 0, false);
	return stuck;
}
#endif

int main(int argc, char **argv)
{
#if CONFIG_M17LINK_HD_RX
	if (argc > 2 && !strcmp(argv[1], "hd")) return hd_ptt(atoi(argv[2]) != 0);
#endif
	return argc > 3 && !strcmp(argv[1], "fuzz") ? fuzz((uint32_t)atoi(argv[2]), (unsigned)atoi(argv[3])) :
		argc > 2 && !strcmp(argv[1], "late") ? late((uint32_t)atoi(argv[2])) : ptt_cases();
}
