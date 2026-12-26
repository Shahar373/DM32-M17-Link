// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3 laboratory: the radio's side of HDRAW version 1 (docs/hd-data/RAW_FRAME_INTERFACE.md), KISS
// data frames on port 3 of the M17 host link; runs in the host link task only.
//
// With CONFIG_M17LINK_HD_TX a computer may also hand over a whole burst (docs/fp3/HOST_CONTRACT.md). It is sent only while the
// operator's permission for host transmissions lasts and HD DATA is chosen on the radio, through the radio core's message
// slot with a packet's checks; every burst that was accepted ends in exactly one final state.
//
// Without it there is no transmitter behind this. HELLO says so (no flag set), and every TX_BEGIN and TX_COMMIT is answered with
// "refused, no transmitter in this firmware"; TX_DATA is dropped unread: there is nowhere to keep it.
#ifndef M17HD_RAW_H
#define M17HD_RAW_H

#include "config.h"
#if CONFIG_M17LINK_HD_DATA
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define M17HD_RAW_PORT		3u
#define M17HD_RAW_LEASE_MS	30000u	// frames stop this long after the last HELLO or RX_ENABLE
#define M17HD_RAW_OUT		404u	// the longest message, every byte escaped

void m17hd_raw_feed(const uint8_t *payload, size_t len, uint32_t now_ms);	// one port 3 frame from the computer
size_t m17hd_raw_next(uint8_t *out, size_t max, uint32_t now_ms);		// one whole KISS frame for it, 0: none
#if CONFIG_M17LINK_HD_SERIAL
bool m17hd_raw_held(uint32_t now_ms);			// a received HD call goes to a computer that has to stay quiet meanwhile
#endif
void m17hd_raw_stop(void);						// the host session is over

#if CONFIG_M17LINK_HD_TX
#define M17HD_RAW_VALID_MS	10000u	// the longest a burst may wait

// What the radio is now, asked in the host link task (m17link_rf.c)
typedef struct {
	bool armed;		// the operator allowed host transmissions, and that has not lapsed
	bool asked;		// that program asked for the status just now, which everything it sends has to follow
	bool inhibit;		// TX inhibit, or a receive-only channel
	bool busy;		// something is being received
	bool running;		// HD DATA is on: there is a burst buffer
	bool live;		// HD LIVE is on
	uint64_t own;		// this radio's address, 0: none
	uint8_t mode;		// 0 standard M17, 1 HD LIVE, 2 HD DATA
	uint32_t generation;	// the selected M17 channel, 0: none
} m17hd_raw_env_t;
void m17hd_raw_env(m17hd_raw_env_t *out);
bool m17hd_raw_owns(uint64_t serial);	// radio task: this request of the message slot is a computer's burst or call
uint32_t m17hd_raw_given_ms(void);	// any task: when received HD frames were last handed to it
#if CONFIG_M17LINK_ROLE_AUTO
void m17hd_raw_starved(void);	// m17link_rf.c: a computer's call on the air ended while its data was missing
#endif
void m17hd_raw_abort(void);	// host link task: ABORT on the KISS port or on the radio; the burst ends as TX_ABORT ends it
#endif

typedef struct {
	uint32_t in, bad, refused, out, bursts;
	bool on;
#if CONFIG_M17LINK_HD_TX
	bool answers;		// the computer said that it answers HD DATA
#endif
} m17hd_raw_stats_t;
const m17hd_raw_stats_t *m17hd_raw_stats(void);
#endif
#endif
