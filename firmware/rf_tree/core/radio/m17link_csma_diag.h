// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link Phase 12.2: a read-only record of the most recent M17 message request's channel access (CSMA).
//
// The radio task writes it from the message pipeline in radio_sm.c (overlay 0309): when a request is accepted or
// refused, at every receiver status sample while it waits for a clear channel, when the access test grants or resets,
// and when the request completes. Any other task (the debug link's view section "m17_csma") reads a copy.
//
// It only observes. It changes no threshold, no decision and no timing of the access test, and nothing here can key
// the transmitter. Every condition that made a sample count as "signal" is counted on its own: several can hold at
// once, and no single one is named unless it held in every busy sample with nothing else beside it (apart from the
// receiver settle time right after a tune, which the first sample nearly always has).
//
// Consistency: one record, one request. m17l_csma_diag_begin() clears the whole record and stamps the new request's
// serial inside a single write, so a reader never sees one request's serial with another's counters. Writes run on
// one task (the radio task); a reader copies under a sequence count and retries on a torn copy (no lock, no RTOS call,
// no heap, nothing that blocks the radio task).
#ifndef M17LINK_CSMA_DIAG_H
#define M17LINK_CSMA_DIAG_H

#include <stdbool.h>
#include <stdint.h>
#include "config.h"

#ifndef CONFIG_M17LINK_CSMA_DIAG
#define CONFIG_M17LINK_CSMA_DIAG	0
#endif

// The record's state
enum {
	M17L_CSMA_NONE = 0,	// no request since power-on
	M17L_CSMA_WAIT,		// waiting for a clear channel
	M17L_CSMA_READY,	// the access test granted; keying at the next tick
	M17L_CSMA_SENDING,	// keyed
	M17L_CSMA_DONE,		// completed: result holds the radio's reason (radio_m17_msg_tx_reason_t)
};

// What the request carries
enum {
	M17L_CSMA_KIND_MESSAGE = 0,	// a packet (SMS or raw): waits for a clear channel
	M17L_CSMA_KIND_STREAM,		// a host stream (KISS port 2): keyed like PTT, no channel access wait
};

// What one status sample saw (bits of m17l_csma_diag_sample's flags). Any of them makes the sample "signal"
#define M17L_CSMA_F_NOT_READY	0x0001u	// the receiver is not ours (another job has it) or cannot receive M17
#define M17L_CSMA_F_SETTLE	0x0002u	// the receiver is on another frequency or inside its settle time after a tune
#define M17L_CSMA_F_NOISE_BAD	0x0004u	// no noise reading (255)
#define M17L_CSMA_F_NOISE_OPEN	0x0008u	// noise below the default squelch's open line: a carrier
#define M17L_CSMA_F_CARRIER	0x0010u	// the receiver reports a carrier
#define M17L_CSMA_F_RSSI_BAD	0x0020u	// RSSI reading invalid (0 or above, or no reading)
#define M17L_CSMA_F_RSSI_BUSY	0x0040u	// RSSI above the busy line
#define M17L_CSMA_F_LOCKED	0x0080u	// the M17 demodulator holds sync: someone is transmitting M17
#define M17L_CSMA_F_GAP_RESET	0x0100u	// this sample followed a gap: the access test restarted
#define M17L_CSMA_F_READY_RESET	0x0200u	// a grant was waiting at this sample: the access test restarted
#define M17L_CSMA_SIGNAL_MASK	0x00FFu

// The final diagnostic, from the counters (m17l_csma_diag_why_name)
enum {
	M17L_CSMA_WHY_NONE = 0,		// not completed
	M17L_CSMA_WHY_SENT,
	M17L_CSMA_WHY_NOT_WAITED,	// refused before any channel sample (context, guard, address, fit)
	M17L_CSMA_WHY_NO_SAMPLES,	// waited but no status sample arrived
	// The next seven: the condition held in every busy sample, and no other condition held apart from the
	// receiver's settle time right after a tune
	M17L_CSMA_WHY_ONLY_RSSI,	// "rssi_above_line"
	M17L_CSMA_WHY_ONLY_NOISE,	// "noise_open"
	M17L_CSMA_WHY_ONLY_CARRIER,
	M17L_CSMA_WHY_ONLY_LOCKED,
	M17L_CSMA_WHY_ONLY_SETTLE,
	M17L_CSMA_WHY_ONLY_NOT_READY,
	M17L_CSMA_WHY_ONLY_INVALID,	// only invalid readings (noise 255, RSSI 0 or none)
	M17L_CSMA_WHY_MIXED,		// busy samples with different or overlapping conditions: see the counters
	M17L_CSMA_WHY_CLEAR_NO_GRANT,	// clear samples were seen but the access test never granted in time
	M17L_CSMA_WHY_GRANT_LOST,	// granted at least once, then reset, and the deadline passed
	M17L_CSMA_WHY_AFTER_GRANT,	// granted; the request then ended for another reason (refused, failed, timeout)
	M17L_CSMA_WHY_OTHER,
	M17L_CSMA_WHY_COUNT
};

typedef struct {
	uint32_t seq;			// sequence count of the copy (even = complete)
	uint64_t serial;		// the request this record belongs to; 0 = none yet
	uint32_t requests;		// requests seen since power-on (this one included)
	uint32_t start_ms, end_ms, last_sample_ms;
	uint32_t samples;		// status samples while waiting
	uint32_t clear;			// samples with no signal condition and no M17 lock
	uint32_t busy;			// samples with at least one condition
	uint32_t n_not_ready, n_settle, n_noise_bad, n_noise_open, n_carrier, n_rssi_bad, n_rssi_busy, n_locked;
	uint32_t alone[8];		// busy samples where flag bit i was the only condition (index = bit of F_*)
	uint32_t only_invalid;		// busy samples with only invalid readings (noise 255 and/or RSSI none)
	uint32_t gap_resets;		// restarts after a gap between samples
	uint32_t ready_resets;		// restarts with a grant waiting (in the sampler or the tick)
	uint32_t grants;		// the access test said send
	uint32_t gap_max_ms, gap_sum_ms;
	int16_t rssi_min, rssi_max;	// valid readings only (INT16_MAX / INT16_MIN until one)
	int16_t rssi_last, rssi_line;	// the last reading and the busy line it was compared with
	uint8_t noise_min, noise_max, noise_last, noise_line;	// noise: smaller = stronger signal; line = opens below
	uint8_t state;			// M17L_CSMA_*
	uint8_t result;			// radio_m17_msg_tx_reason_t when DONE, else 0
	uint8_t why;			// M17L_CSMA_WHY_*
	uint8_t first_busy;		// the flags of the first busy sample
	uint8_t kind;			// M17L_CSMA_KIND_*
	uint16_t last_flags;		// the flags of the last sample
} m17l_csma_diag_t;

#if CONFIG_M17LINK_CSMA_DIAG
// Radio task only
void m17l_csma_diag_begin(uint64_t serial, uint8_t kind, uint32_t now_ms, int16_t rssi_line, uint8_t noise_line);
void m17l_csma_diag_sample(uint16_t flags, int16_t rssi_dbm, uint8_t noise, uint32_t now_ms);
void m17l_csma_diag_grant(uint32_t now_ms);
void m17l_csma_diag_ready_reset(uint32_t now_ms);
void m17l_csma_diag_sending(uint32_t now_ms);
void m17l_csma_diag_end(uint64_t serial, uint8_t result, uint32_t now_ms);
#else
static inline void m17l_csma_diag_begin(uint64_t s, uint8_t k, uint32_t n, int16_t r, uint8_t q)
{ (void)s; (void)k; (void)n; (void)r; (void)q; }
static inline void m17l_csma_diag_sample(uint16_t f, int16_t r, uint8_t q, uint32_t n) { (void)f; (void)r; (void)q; (void)n; }
static inline void m17l_csma_diag_grant(uint32_t n) { (void)n; }
static inline void m17l_csma_diag_ready_reset(uint32_t n) { (void)n; }
static inline void m17l_csma_diag_sending(uint32_t n) { (void)n; }
static inline void m17l_csma_diag_end(uint64_t s, uint8_t r, uint32_t n) { (void)s; (void)r; (void)n; }
#endif

// Any task: a consistent copy (false: none could be taken, which a single-task writer makes practically impossible)
bool m17l_csma_diag_get(m17l_csma_diag_t *out);
const char *m17l_csma_diag_why_name(uint8_t why);
const char *m17l_csma_diag_state_name(uint8_t state);
#if CONFIG_M17LINK_CSMA_DIAG
// Debug link view section "m17_csma" (core/m17link/m17link_csma_view.c)
#include "debuglink/dl_fmt.h"
void m17link_csma_view(dl_text_t *t);
#endif
// The pure classification, for the host tests: the final diagnostic from a record and the radio's result
uint8_t m17l_csma_diag_classify(const m17l_csma_diag_t *d, uint8_t result);

#endif
