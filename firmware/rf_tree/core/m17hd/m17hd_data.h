// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3 laboratory: HD DATA received by the radio (docs/fp3/HD_LAB.md). Two users of one stream of bursts:
//   - the radio itself: one short object at a time (text, position, telemetry), reassembled by the bounded receiver the
//     host tests also run (hddata/c/m17l_hdmin.c), checked, and left in a mailbox for the UI task;
//   - a computer on the serial link: every header and data frame as soft values (docs/hd-data/RAW_FRAME_INTERFACE.md),
//     which it decodes itself. Files and recorded voice exist only there: this radio stores neither.
// Receive only. A transfer that wants an answer never gets one from this radio: the answer is counted, not sent.
//
// Memory: m17hd_data_t is lent for as long as the mode is on (the shared block of m17l_pool.h). The mailbox is static, so
// an object that was accepted survives a change of channel or mode.
#ifndef M17HD_DATA_H
#define M17HD_DATA_H

#include "config.h"
#if CONFIG_M17LINK_HD_DATA
#include "m17hd.h"

// Envelope (10 bytes) + the longest text the messenger keeps. Longer: refused whole, never cut
#ifndef M17L_MSGR_TEXT
#define M17HD_TEXT_MAX	160u
#else
#define M17HD_TEXT_MAX	M17L_MSGR_TEXT
#endif
#define HDM_MAX_OBJECT	(10u + M17HD_TEXT_MAX)
#define HDM_EXTERN_DECODE
#include "hdmin/m17l_hdmin.h"

#define M17HD_RAW_SLOTS	8u		// 320 ms of frames towards the computer
#define M17HD_RAW_BODY	(1u + 9u + M17HD_PAY_BITS / 2u)	// op, reception, sequence, kind, time, quality, soft values
#define M17HD_MAIL	2u
#define M17HD_RAW_BURST	64u		// frames of a burst from the computer

typedef struct {
	uint8_t len, b[M17HD_RAW_BODY];
} m17hd_raw_slot_t;

typedef struct m17hd_data {
	hdm_rx_t rx;
	hdm_scratch_t s;
	m17hd_data_work_t work;
	bool known;			// this station has an address: without one nothing is for us
	bool read;			// this burst has had a header that was read
	bool data;			// this burst's data frames are for this station
#if CONFIG_M17LINK_HD_TX
	bool answered;			// this burst is a station's answer to us: heard holds it
	hdm_hdr_t heard;
#endif
	// towards the computer
	bool raw_open;			// a reception that has not had its end
	uint8_t raw_seq;
	uint16_t raw_id;
	uint32_t raw_ms;		// its last frame
	volatile uint8_t head, tail;
	m17hd_raw_slot_t ring[M17HD_RAW_SLOTS];
#if CONFIG_M17LINK_HD_TX
	// The computer's burst (m17hd_raw.c): written by the host link task before it asks for the transmission, then left alone
	// until the message slot has reported its end
	struct {
		uint8_t n, headers[M17HD_RAW_BURST / 8u];
		uint8_t frames[M17HD_RAW_BURST][M17HD_PAY_BITS / 8];
	} burst;
#endif
} m17hd_data_t;

typedef struct {
	uint8_t src[6];
	uint16_t n;
	uint8_t obj[HDM_MAX_OBJECT];
} m17hd_mail_t;

// Counters since power-on, one writer (the receiver's task)
typedef struct {
	uint32_t bursts, header_fail;	// headers of data bursts; headers of unknown kind whose CRC failed
	uint32_t others;		// ... for another station
	uint32_t frames;		// data frame units of bursts for this station
	uint32_t delivered, repeats, damaged, refused;	// objects
	uint32_t full;			// ... refused because the mailbox was full: the UI task did not run
	uint32_t withheld;		// answers this radio did not send
	uint32_t raw_dropped;		// frames the computer did not get: the ring was full
	uint8_t have, want;		// frames of the object being received, 0 0 none
} m17hd_data_stats_t;

extern const m17hd_data_hooks_t m17hd_data_hooks;	// ctx: the m17hd_data_t

// d: zeroed. Before the receiver may use it / after it can no longer (the air session is closed)
void m17hd_data_open(m17hd_data_t *d);
void m17hd_data_close(void);
void m17hd_data_station(m17hd_data_t *d, uint64_t own);	// this station's address: what is for us. The session is closed
const m17hd_data_stats_t *m17hd_data_stats(void);

// UI task: the oldest object, whole and checked. False: none
bool m17hd_data_take(m17hd_mail_t *out);

#if CONFIG_M17LINK_HD_TX
// UI task (m17hd_link.c), each once: the answer owed to a station whose burst has ended; a station's answer to us
bool m17hd_data_answer(hdm_hdr_t *out);
bool m17hd_data_answered(hdm_hdr_t *out);
#endif

void m17hd_data_limit(int8_t *L);	// 368 values to four bits, by their own mean (also for the self-test)

// Host link task (m17hd_raw.c)
void m17hd_data_raw(bool on);			// the computer wants frames
unsigned m17hd_data_raw_take(uint8_t *out, unsigned max);	// the next body (op first, no CRC), 0: none
#if CONFIG_M17LINK_HD_TX
// The computer's burst, frame i as kind (1 header, 2 data) and 46 bytes. False: HD DATA is not running (its memory is not
// ours). The number of frames is set last: a burst without it is not sent, and it is gone when the mode ends
bool m17hd_data_burst_put(unsigned i, const uint8_t *unit);
bool m17hd_data_burst_get(unsigned i, uint8_t *unit);
bool m17hd_data_burst_count(uint8_t n);
#endif
#endif
#endif
