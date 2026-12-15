// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link Phase 12.2: the most recent M17 message request's channel access, read only (m17link_csma_diag.h).
#include "radio/m17link_csma_diag.h"

#if CONFIG_M17LINK_CSMA_DIAG
#include <string.h>

// radio_m17_msg_tx_reason_t (core/radio/radio_m17_msg_tx.h, PR 1593). Repeated here so this file needs no radio
// header; m17lCsmaDiagTest checks that the values still match
#define R_SENT		1u
#define R_BUSY		2u

// Zero until the first request (state M17L_CSMA_NONE): every reader stops at that state, and m17l_csma_diag_begin()
// sets the min/max sentinels. Phase 16.1D: no initializer, so the record is .bss, not .data and its flash copy
static m17l_csma_diag_t rec;
static uint32_t requests;

// One writer (the radio task). The count is odd while a write is under way; a reader that sees it odd or changed
// copies again. The barriers keep the compiler from moving the record's stores across the count's
static inline void wbegin(void)
{
	__atomic_store_n(&rec.seq, rec.seq + 1u, __ATOMIC_RELAXED);
	__atomic_thread_fence(__ATOMIC_RELEASE);
}

static inline void wend(void)
{
	__atomic_thread_fence(__ATOMIC_RELEASE);
	__atomic_store_n(&rec.seq, rec.seq + 1u, __ATOMIC_RELAXED);
}

void m17l_csma_diag_begin(uint64_t serial, uint8_t kind, uint32_t now_ms, int16_t rssi_line, uint8_t noise_line)
{
	wbegin();
	uint32_t seq = rec.seq;
	memset(&rec, 0, sizeof rec);
	rec.seq = seq;
	rec.serial = serial;
	rec.requests = ++requests;
	rec.start_ms = rec.last_sample_ms = now_ms;
	rec.rssi_min = INT16_MAX;
	rec.rssi_max = INT16_MIN;
	rec.noise_min = UINT8_MAX;
	rec.rssi_line = rssi_line;
	rec.noise_line = noise_line;
	rec.kind = kind;
	rec.state = kind == M17L_CSMA_KIND_STREAM ? M17L_CSMA_READY : M17L_CSMA_WAIT;
	wend();
}

void m17l_csma_diag_sample(uint16_t flags, int16_t rssi_dbm, uint8_t noise, uint32_t now_ms)
{
	if (rec.state != M17L_CSMA_WAIT && rec.state != M17L_CSMA_READY)
		return;
	wbegin();
	if (rec.samples != 0) {
		uint32_t gap = now_ms - rec.last_sample_ms;
		if (gap > rec.gap_max_ms)
			rec.gap_max_ms = gap;
		rec.gap_sum_ms += gap;
	}
	rec.last_sample_ms = now_ms;
	rec.samples++;
	rec.last_flags = flags;
	if (flags & M17L_CSMA_F_GAP_RESET)
		rec.gap_resets++;
	if (flags & M17L_CSMA_F_READY_RESET) {
		rec.ready_resets++;
		rec.state = M17L_CSMA_WAIT;
	}
	uint16_t sig = flags & M17L_CSMA_SIGNAL_MASK;
	if (sig == 0) {
		rec.clear++;
	} else {
		rec.busy++;
		if (rec.first_busy == 0)
			rec.first_busy = (uint8_t)sig;
		rec.n_not_ready += (sig & M17L_CSMA_F_NOT_READY) != 0;
		rec.n_settle += (sig & M17L_CSMA_F_SETTLE) != 0;
		rec.n_noise_bad += (sig & M17L_CSMA_F_NOISE_BAD) != 0;
		rec.n_noise_open += (sig & M17L_CSMA_F_NOISE_OPEN) != 0;
		rec.n_carrier += (sig & M17L_CSMA_F_CARRIER) != 0;
		rec.n_rssi_bad += (sig & M17L_CSMA_F_RSSI_BAD) != 0;
		rec.n_rssi_busy += (sig & M17L_CSMA_F_RSSI_BUSY) != 0;
		rec.n_locked += (sig & M17L_CSMA_F_LOCKED) != 0;
		if ((sig & (sig - 1u)) == 0)
			rec.alone[__builtin_ctz(sig)]++;
		if ((sig & ~(M17L_CSMA_F_NOISE_BAD | M17L_CSMA_F_RSSI_BAD | M17L_CSMA_F_RSSI_BUSY)) == 0 &&
		    (sig & (M17L_CSMA_F_NOISE_BAD | M17L_CSMA_F_RSSI_BAD)) != 0 &&
		    (!(sig & M17L_CSMA_F_RSSI_BUSY) || (sig & M17L_CSMA_F_RSSI_BAD)))
			rec.only_invalid++;	// an invalid RSSI also reads as above the line: count it as invalid
	}
	rec.rssi_last = rssi_dbm;
	if (rssi_dbm < 0 && rssi_dbm != INT16_MIN) {
		if (rssi_dbm < rec.rssi_min)
			rec.rssi_min = rssi_dbm;
		if (rssi_dbm > rec.rssi_max)
			rec.rssi_max = rssi_dbm;
	}
	rec.noise_last = noise;
	if (noise != UINT8_MAX) {
		if (noise < rec.noise_min)
			rec.noise_min = noise;
		if (noise > rec.noise_max)
			rec.noise_max = noise;
	}
	wend();
}

void m17l_csma_diag_grant(uint32_t now_ms)
{
	(void)now_ms;
	if (rec.state != M17L_CSMA_WAIT)
		return;
	wbegin();
	rec.grants++;
	rec.state = M17L_CSMA_READY;
	wend();
}

void m17l_csma_diag_ready_reset(uint32_t now_ms)
{
	(void)now_ms;
	if (rec.state != M17L_CSMA_READY)
		return;
	wbegin();
	rec.ready_resets++;
	rec.state = M17L_CSMA_WAIT;
	wend();
}

void m17l_csma_diag_sending(uint32_t now_ms)
{
	(void)now_ms;
	if (rec.state != M17L_CSMA_READY)
		return;
	wbegin();
	rec.state = M17L_CSMA_SENDING;
	wend();
}

void m17l_csma_diag_end(uint64_t serial, uint8_t result, uint32_t now_ms)
{
	// A completion for another request (never expected: one slot) must not close this record
	if (serial != rec.serial || rec.state == M17L_CSMA_DONE || rec.state == M17L_CSMA_NONE)
		return;
	wbegin();
	rec.end_ms = now_ms;
	rec.result = result;
	rec.state = M17L_CSMA_DONE;
	rec.why = m17l_csma_diag_classify(&rec, result);
	wend();
}

uint8_t m17l_csma_diag_classify(const m17l_csma_diag_t *d, uint8_t result)
{
	if (result == R_SENT)
		return M17L_CSMA_WHY_SENT;
	if (d->grants != 0)
		return result == R_BUSY ? M17L_CSMA_WHY_GRANT_LOST : M17L_CSMA_WHY_AFTER_GRANT;
	if (result != R_BUSY)
		return d->samples == 0 ? M17L_CSMA_WHY_NOT_WAITED : M17L_CSMA_WHY_OTHER;
	if (d->samples == 0)
		return M17L_CSMA_WHY_NO_SAMPLES;
	if (d->busy == 0)
		return M17L_CSMA_WHY_CLEAR_NO_GRANT;
	if (d->clear != 0)
		return d->clear >= d->busy ? M17L_CSMA_WHY_CLEAR_NO_GRANT : M17L_CSMA_WHY_MIXED;
	// Every sample was busy. Name one condition only if it held in every busy sample and nothing else held, apart
	// from the receiver's settle time (the first sample or two after a tune always has it). Otherwise: mixed
	const uint32_t n[8] = { d->n_not_ready, d->n_settle, d->n_noise_bad, d->n_noise_open, d->n_carrier,
				d->n_rssi_bad, d->n_rssi_busy, d->n_locked };
	static const struct { uint8_t bit; uint8_t why; } one[] = {
		{ 6, M17L_CSMA_WHY_ONLY_RSSI }, { 3, M17L_CSMA_WHY_ONLY_NOISE }, { 4, M17L_CSMA_WHY_ONLY_CARRIER },
		{ 7, M17L_CSMA_WHY_ONLY_LOCKED }, { 0, M17L_CSMA_WHY_ONLY_NOT_READY },
	};
	for (unsigned i = 0; i < sizeof one / sizeof one[0]; i++) {
		if (n[one[i].bit] != d->busy)
			continue;
		uint32_t others = 0;
		for (unsigned k = 0; k < 8; k++)
			if (k != one[i].bit && k != 1u)
				others += n[k];
		if (others == 0)
			return one[i].why;
	}
	if (d->n_settle == d->busy && d->n_settle == d->alone[1])
		return M17L_CSMA_WHY_ONLY_SETTLE;
	if (d->only_invalid + d->n_settle >= d->busy && d->only_invalid != 0 &&
	    d->n_not_ready + d->n_noise_open + d->n_carrier + d->n_locked == 0)
		return M17L_CSMA_WHY_ONLY_INVALID;
	return M17L_CSMA_WHY_MIXED;
}

bool m17l_csma_diag_get(m17l_csma_diag_t *out)
{
	for (unsigned tries = 0; tries < 8; tries++) {
		uint32_t s0 = __atomic_load_n(&rec.seq, __ATOMIC_RELAXED);
		__atomic_thread_fence(__ATOMIC_ACQUIRE);
		if (s0 & 1u)
			continue;
		memcpy(out, (const void *)&rec, sizeof *out);
		__atomic_thread_fence(__ATOMIC_ACQUIRE);
		if (__atomic_load_n(&rec.seq, __ATOMIC_RELAXED) == s0) {
			out->seq = s0;
			return true;
		}
	}
	return false;
}

const char *m17l_csma_diag_why_name(uint8_t why)
{
	static const char *const n[M17L_CSMA_WHY_COUNT] = {
		"none", "sent", "not_waited", "no_samples", "rssi_above_line", "noise_open", "carrier",
		"m17_lock", "rx_settle", "rx_not_ready", "invalid_reading", "mixed",
		"clear_no_grant", "grant_lost", "after_grant", "other",
	};
	return why < M17L_CSMA_WHY_COUNT ? n[why] : "unknown";
}

const char *m17l_csma_diag_state_name(uint8_t state)
{
	static const char *const n[] = { "none", "wait", "ready", "sending", "done" };
	return state < sizeof n / sizeof n[0] ? n[state] : "unknown";
}
#endif
