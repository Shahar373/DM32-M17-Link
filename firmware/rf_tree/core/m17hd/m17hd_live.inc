// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3: HD LIVE for a computer (docs/fp3/HD_VOICE_SERIAL.md), part of m17hd_raw.c: the same port, checks and results.
//
// The frames of a call wait in the message slot's own memory, which is held from V_BEGIN on; so there is no buffer of their own, and
// one of the radio's own messages and a computer's call exclude each other from the beginning.
#include "m17hd_tx.h"
#include "m17hd_voice.h"

enum { V_HELLO = 0x10, V_RX_ENABLE, V_BEGIN, V_DATA, V_END, V_ABORT, V_INFO = 0xA0, V_TX_STATE = 0xA4, V_TX_LEVEL };
enum { R_LATE = 13, R_SOURCE, R_CODEC };
#define V_FIRST		4u		// units before the channel is asked for
#define V_FILL_MS	2000u		// ... which must be here by then
#define V_CLEAR_MS	900u		// and it must be clear by then
#define V_TURN_MS	200u		// a computer this quiet is not about to send
#define V_HOLD_MS	2000u		// after a received call: time for the computer to speak again

enum { V_NONE, V_FILLING, V_IN_SLOT, V_RUNNING };
static struct {
	uint8_t phase, end_state, end_why;
	bool tell_accepted, tell_air, hello, rx, turn;
	uint16_t id;
	uint32_t until, heard, lease, rx_ms;
	uint64_t serial;
} v;
// Final states that wait to be told. [0] is the last call's and stays for a repeated V_BEGIN; [1] a refusal beside a running call;
// [2] the last call of which anything was sent, also after refused ones
static struct { uint16_t id, units; uint8_t state, why, filled; bool tell; } vend[3];

static bool live_busy(void) { return v.phase != V_NONE; }

static void vfinal(unsigned i, uint16_t id, uint8_t state, uint8_t why)
{
	vend[i].id = id;
	vend[i].state = state;
	vend[i].why = why;
	vend[i].units = i == 0 ? m17hd_live.frames : 0;
	vend[i].filled = i == 0 ? m17hd_live.filled : 0;
	vend[i].tell = true;
}

static void live_end(uint8_t state, uint8_t why)
{
	if (state == DONE && m17hd_live.why != M17HD_LIVE_OK) {
		state = ABORTED;
		why = m17hd_live.why == M17HD_LIVE_LATE ? R_LATE : R_TIMEOUT;
	}
	vfinal(0, v.id, state, why);
	if (v.phase >= V_IN_SLOT && radio_m17_hd_tx_started(v.serial)) {
		vend[2] = vend[0];
		vend[2].tell = false;
	}
	v.phase = V_NONE;
}

static void live_cancel(uint8_t state, uint8_t why)
{
	if (v.phase == V_FILLING) {
		radio_m17_hd_live_drop(v.serial);
		live_end(state, why);
	} else if (v.phase != V_NONE && v.end_state == 0) {
		v.end_state = state;
		v.end_why = why;
		radio_m17_hd_tx_cancel(v.serial);
	}
}

// A received call is being handed over: the computer must not write, so its silence ends nothing
bool m17hd_raw_held(uint32_t now) { return v.rx && (int32_t)(now - v.rx_ms) < (int32_t)V_HOLD_MS; }

static void live_step(uint32_t now)
{
	m17hd_raw_env_t e;
	radio_m17_msg_tx_result_t r;

	if (v.rx && now - v.lease > M17HD_RAW_LEASE_MS && !m17hd_raw_held(now)) {
		v.rx = false;
		m17hd_voice_tap(false);
	}
	if (v.phase == V_NONE)
		return;
	if (v.phase >= V_IN_SLOT) {
		bool ours = radio_get_m17_msg_tx_result_of(v.serial, &r);

		if (v.phase == V_IN_SLOT && radio_m17_hd_tx_started(v.serial)) {
			v.phase = V_RUNNING;
			v.tell_air = true;
		}
		if (ours) {
#if CONFIG_M17LINK_ROLE_AUTO
			// Not ended by the computer or by us, no V_END, and nothing heard from it: PTT grounds that wire
			bool starved = v.phase == V_RUNNING && v.end_state == 0 &&
				       (m17hd_live.why == M17HD_LIVE_LATE || (m17hd_live.total == 0xFFFFu && now - v.heard >= V_TURN_MS));
#endif
			outcome(r.reason, v.end_state, v.end_why, live_end);
#if CONFIG_M17LINK_ROLE_AUTO
			if (starved)
				m17hd_raw_starved();
#endif
			return;
		}
	}
	m17hd_raw_env(&e);
	uint8_t state = v.phase == V_RUNNING ? ABORTED : REFUSED;

	if (e.inhibit)
		live_cancel(state, R_CHECK);
	else if (!e.armed)
		live_cancel(state, R_NOT_ARMED);
	else if (v.phase != V_RUNNING && (int32_t)(now - v.until) >= 0)
		live_cancel(v.phase == V_FILLING ? EXPIRED : REFUSED, v.phase == V_FILLING ? R_NONE : R_CHANNEL);
	if (v.phase != V_FILLING || (m17hd_live.put < V_FIRST && m17hd_live.put < m17hd_live.total))
		return;
	if (!e.live || e.generation == 0) {
		live_cancel(REFUSED, R_MODE);
	} else if (radio_req_m17_hd_live_go(v.serial)) {
		v.phase = V_IN_SLOT;
		v.until = now + V_CLEAR_MS;
	} else {
		live_end(REFUSED, R_BUSY);
	}
}

static uint64_t be48(const uint8_t *b) { return (uint64_t)be16(b) << 32 | be32(b + 2); }

static void live_begin(const uint8_t *b, uint32_t now)
{
	uint16_t id = be16(b);
	uint64_t src = be48(b + 8);
	m17hd_raw_env_t e;

	if (v.phase != V_NONE) {
		if (v.id != id)
			vfinal(1, id, REFUSED, R_BUSY);
		return;
	}
	for (unsigned i = 0; i < 3; i += 2)
		if (vend[i].state != 0 && vend[i].id == id) {
			vend[i].tell = true;	// never a second transmission of one call
			return;
		}
	if (vend[0].tell)
		vend[1] = vend[0];		// two calls in one breath: the end of the first is still told
	m17hd_raw_env(&e);
	memset(&m17hd_live, 0, sizeof m17hd_live);
	m17hd_live.total = 0xFFFFu;
	v.id = id;
	v.end_state = 0;
	v.tell_accepted = v.tell_air = false;
	uint8_t why = b[14] != M17HD_CODEC_IMBE ? R_CODEC : !e.live || e.generation == 0 ? R_MODE : !e.armed ? R_NOT_ARMED :
		      e.inhibit ? R_CHECK : !e.asked ? R_NOT_ASKED : src != 0 && src != e.own ? R_SOURCE : tx.phase != NOTHING ? R_BUSY : R_NONE;

	if (why == R_NONE) {
		v.serial = radio_req_m17_hd_live(e.generation, be48(b + 2));
		why = v.serial == 0 ? R_BUSY : R_NONE;
	}
	if (why != R_NONE) {
		live_end(REFUSED, why);
		return;
	}
	v.phase = V_FILLING;
	v.until = now + V_FILL_MS;
	v.tell_accepted = true;
}

static bool live_put(const uint8_t *unit)
{
	uint16_t put = m17hd_live.put;

	if ((uint16_t)(put - __atomic_load_n(&m17hd_live.got, __ATOMIC_ACQUIRE)) >= M17HD_LIVE_RING)
		return false;
	for (unsigned i = 0; i < 2; i++)
		if (!radio_m17_hd_live_put(v.serial, put % M17HD_LIVE_RING * M17HD_LIVE_UNIT + i * M17HD_IMBE_BYTES,
					   unit != NULL ? unit + i * M17HD_IMBE_BYTES : imbe_silence, M17HD_IMBE_BYTES))
			return false;
	__atomic_store_n(&m17hd_live.put, (uint16_t)(put + 1u), __ATOMIC_RELEASE);
	return true;
}

static void live_data(const uint8_t *b, size_t n)
{
	unsigned at = be16(b + 2);

	if (at >= M17HD_LIVE_MAX)
		return;
	for (b += 4, n -= 4; n != 0; b += M17HD_LIVE_UNIT, n -= M17HD_LIVE_UNIT, at++) {
		if (at < m17hd_live.put)
			continue;		// this one is here
		if (at - m17hd_live.got >= M17HD_LIVE_RING)
			return;
		while (m17hd_live.put < at) {	// lost on the cable
			if (!live_put(NULL))
				return;
			m17hd_live.filled++;
		}
		if (!live_put(b))
			return;
	}
}

// One of the computer's messages; false: it is damaged
static bool live_feed(uint8_t op, const uint8_t *b, size_t n, uint32_t now)
{
	live_step(now);
	if (op <= V_RX_ENABLE) {
		if (n != 1)
			return false;
		v.lease = now;
		if (op == V_HELLO) {
			v.hello = true;
		} else {
			v.rx = b[0] == 1;
			v.rx_ms = now - V_HOLD_MS;
			m17hd_voice_tap(v.rx);
		}
		return true;
	}
	v.heard = now;
	v.turn = true;
	if (op == V_BEGIN) {
		if (n < 15)
			return false;
		live_begin(b, now);
		return true;
	}
	if (op == V_DATA ? n <= 4 || (n - 4) % M17HD_LIVE_UNIT != 0 : n != (op == V_END ? 4u : 2u))
		return false;
	if (v.phase == V_NONE || v.id != be16(b))
		return true;
	if (op == V_DATA)
		live_data(b, n);
	else if (op == V_ABORT)
		live_cancel(ABORTED, R_NONE);
	else if (be16(b + 2) == 0)
		live_cancel(ABORTED, R_NONE);	// nothing was said
	else
		__atomic_store_n(&m17hd_live.total, be16(b + 2), __ATOMIC_RELEASE);
	return true;
}

static void put_be16(uint8_t *m, unsigned x)
{
	m[0] = (uint8_t)(x >> 8);
	m[1] = (uint8_t)x;
}

static size_t live_state(uint8_t *m, uint16_t id, uint8_t state, uint8_t why, uint16_t units, uint8_t filled, uint32_t now)
{
	m[0] = V_TX_STATE;
	put_be16(m + 1, id);
	m[3] = state;
	m[4] = why;
	put_be16(m + 5, units);
	m[7] = filled;
	put_be16(m + 8, now >> 16);
	put_be16(m + 10, now);
	return 12;
}

static size_t live_next(uint8_t *m, uint32_t now)
{
	live_step(now);
	if (v.hello) {
		m17hd_raw_env_t e;

		v.hello = false;
		m17hd_raw_env(&e);
		const uint8_t info[] = { V_INFO, VERSION, (uint8_t)(2u | e.armed << 2 | e.live << 3 | e.inhibit << 4), M17HD_CODEC_IMBE, M17HD_LIVE_UNIT, 8,
					 V_FIRST, M17HD_LIVE_RING, M17HD_LIVE_MAX / 25u };

		memcpy(m, info, sizeof info);
		return sizeof info;
	}
	// During a call the two ends take turns on the line: we speak when the computer has just spoken, or is quiet
	if (v.phase != V_NONE && !v.turn && now - v.heard < V_TURN_MS)
		return 0;
	if (v.tell_accepted) {
		v.tell_accepted = false;
		return live_state(m, v.id, ACCEPTED, R_NONE, 0, 0, now);
	}
	if (v.tell_air) {
		v.tell_air = false;
		return live_state(m, v.id, ON_AIR, R_NONE, 0, 0, now);
	}
	for (unsigned i = 3; i-- > 0;)
		if (vend[i].tell) {
			vend[i].tell = false;
			return live_state(m, vend[i].id, vend[i].state, vend[i].why, vend[i].units, vend[i].filled, now);
		}
	if (v.phase != V_NONE && v.turn) {
		v.turn = false;
		m[0] = V_TX_LEVEL;
		put_be16(m + 1, v.id);
		put_be16(m + 3, m17hd_live.put);
		m[5] = (uint8_t)(m17hd_live.put - m17hd_live.got);
		return 6;
	}
	size_t k = v.rx ? m17hd_voice_tap_take(m, now) : 0;

	if (k != 0)
		given = v.rx_ms = now;
	return k;
}

static void live_stop(void)
{
	live_cancel(ABORTED, R_SESSION);
	v.hello = v.rx = false;
	m17hd_voice_tap(false);
}
