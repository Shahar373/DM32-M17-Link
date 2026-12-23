// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3: HD DATA sent by the radio itself (docs/fp3/FULL.md): one short object at a time (text, position or
// telemetry) with selective repeat, and the answers to what it received. UI task only.
//
// The rules of the exchange are the bounded sender's (hddata/c/m17l_hdmin.c), which the host tests run against the
// computer's implementation. This file gives it the radio: every burst goes through the message slot of the radio core,
// so CSMA, the TX inhibit, the channel's rules, the time-out and the operator's PTT hold for it as for any M17 message.
//
// Nothing is sent twice on a guess. After a burst whose fate is not known the next thing on air is a question; data are
// repeated only when the other station said what is missing. Without any answer the result is UNKNOWN, and stays so until
// the operator acts.
#ifndef M17HD_LINK_H
#define M17HD_LINK_H

#include "config.h"
#if CONFIG_M17LINK_HD_TX
#include <stdbool.h>
#include <stdint.h>

#define M17HD_LINK_WAIT_MS	3000u	// silence after a burst before the first question; +1.5 s for each one after it
#define M17HD_LINK_DEFER_MS	2000u	// a busy channel or radio: the same burst again after this
#define M17HD_LINK_DEFERS	20u	// ... at most this often in one transfer
#define M17HD_LINK_LIFE_MS	120000u	// a transfer ends after this, whatever it waits for
#define M17HD_LINK_ANSWER_MS	2500u	// an answer that did not get on air in this time is dropped: the sender asks

typedef enum {
	M17HD_LINK_NONE,		// nothing sent since power-on
	M17HD_LINK_WAITING,		// for the channel, nothing on air yet
	M17HD_LINK_ON_AIR,		// a burst has been sent; more to come, or an answer is awaited
	M17HD_LINK_DELIVERED,		// the other station has confirmed the whole object
	M17HD_LINK_UNKNOWN,		// on air, no confirmation: it may have arrived
	M17HD_LINK_REJECTED,		// the other station refused it
	M17HD_LINK_NOT_SENT,		// nothing was on air (why)
	M17HD_LINK_INTERRUPTED,		// the other station said that parts are missing, and they could not be sent
} m17hd_link_state_t;

typedef struct {
	uint64_t own;			// this station's address, 0: none
	uint32_t generation;		// the selected channel (radio_m17_selected_t), 0: no M17 channel
	bool on;			// the mode HD DATA is running
	bool free;			// the message slot is free and nothing else of the radio's own wants it
	bool inhibit;			// TX inhibit is on, or the channel is receive-only
	bool answer;			// the operator allows receipts, and no computer answers in the radio's place
} m17hd_link_in_t;

typedef struct {
	uint8_t state;			// m17hd_link_state_t
	uint8_t why;			// NOT_SENT: radio_m17_msg_tx_reason_t; REJECTED: the station's reason
	uint8_t frames, missing;	// data frames of the object, and those not confirmed
	uint8_t bursts, queries;
	uint32_t token;
	uint32_t answers, answers_lost;	// since power-on: sent; not sent (receipts off, or the channel stayed busy)
} m17hd_link_view_t;

// Start an object (hddata/m17link_hd/objects.py). The same object with the same session again is no duplicate for the
// receiver. Returns a token, 0: another object is being sent, no station, or not a valid object
uint32_t m17hd_link_send(const m17hd_link_in_t *in, uint64_t dst, const uint8_t *obj, unsigned n, uint16_t session);
bool m17hd_link_busy(void);		// an object or an answer of ours is on its way
void m17hd_link_cancel(void);		// the operator's: no more bursts. What was on air stays UNKNOWN
void m17hd_link_poll(const m17hd_link_in_t *in);	// every UI tick
void m17hd_link_view(m17hd_link_view_t *out);
#endif
#endif
