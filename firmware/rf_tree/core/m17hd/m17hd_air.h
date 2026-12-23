// SPDX-License-Identifier: MIT
// DM32-M17-Link research: standard M17 and the experimental HD voice frames received on one channel. The air mode is
// M17's with the two BERT words exchanged for the three HD ones: every M17 stream, packet and end goes to M17's own
// hooks unchanged, and an HD frame goes to m17hd_rx.c. Receive only: the mode has nothing to send.
#ifndef M17HD_AIR_H
#define M17HD_AIR_H

#include "config.h"
#if CONFIG_M17LINK_HD_RX
#include "../air/air_framer.h"
#include "m17hd.h"

// Codec frames between the provider's task and the audio callback: 320 ms, as M17's queue
#define M17HD_QUEUE		16u
typedef struct {
	uint8_t seq;		// the call it belongs to
	uint8_t lost;
	uint8_t imbe[M17HD_IMBE_BYTES];
} m17hd_entry_t;

// What a session borrows beside M17's engine block (core/radio/radio_m17.c)
typedef struct {
	m17hd_rx_t rx;
	m17hd_entry_t q[M17HD_QUEUE];
} m17hd_session_t;

// A time measured with hal_micros: count, longest, running average (1/16 weight, x 16)
typedef struct {
	uint32_t n, max, avg16;
} m17hd_time_t;
void m17hd_time_add(m17hd_time_t *t, uint32_t us);

typedef struct {
	m17hd_time_t header, voice;	// a header or a voice frame in the head hook: levels, Viterbi, error count
	uint32_t late;			// ... of either that took a quarter of its 40 ms or more
} m17hd_air_times_t;

extern const air_mode_t m17hd_air_mode;
#if CONFIG_M17LINK_HD_DATA
extern const air_mode_t m17hd_data_air_mode;	// the same with the HD DATA word: every place of the framer's sync table
#endif
// Radio task, before the air session opens and after it closed. soft: the framer's soft buffer (the mode keeps it raw)
void m17hd_air_begin(m17hd_session_t *s, const int8_t *soft);
#if CONFIG_M17LINK_HD_DATA
struct m17hd_data;
void m17hd_air_data(m17hd_session_t *s, struct m17hd_data *d);	// after begin, before the air session opens: HD DATA too
#endif
void m17hd_air_end(void);
const m17hd_rx_t *m17hd_air_rx(void);	// NULL: no session
const m17hd_air_times_t *m17hd_air_times(void);
#if CONFIG_M17LINK_HD_TX
void m17hd_air_tx_ended(void);	// the provider's task: our own transmission ended whatever call was open
#endif
void m17hd_air_retuned(void);
#endif
#endif
