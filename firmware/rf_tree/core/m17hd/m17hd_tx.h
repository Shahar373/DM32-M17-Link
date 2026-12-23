// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3: what the radio sends in HD (docs/fp3/FULL.md): the frame source behind M17's transmit engine.
//
// This is not a transmitter of its own. The engine (core/m17/m17_engine.c) asks for one 40 ms frame at a time when it has
// been started with cfg.hd, and the engine is started, keyed, timed and stopped by exactly the code that does it for M17:
// the PTT, the TX inhibit, the channel guard, CSMA, the time-out and the permission are the same ones.
//
// Two sources, one at a time: a voice call (the encoder's queue, below) or a burst of frames that are coded already.
#ifndef M17HD_TX_H
#define M17HD_TX_H

#include "config.h"
#if CONFIG_M17LINK_HD_TX
#include <stdbool.h>
#include <stdint.h>
#include "../mbe/imbe.h"
#include "../mbe/mbe_est.h"
#include "m17hd_air.h"
#include "m17hd_voice.h"

#define M17HD_BURST_MAX		64u		// frames of one burst, headers included: 2.6 s on air
#define M17HD_CODED_BYTES	(M17HD_PAY_BITS / 8u)

// The encoder's memory: in Codec 2's workspace, as the decoder's (a radio does not speak and listen at once)
typedef struct {
	m17hd_codec_mem_t c;
	mbe_est_state_t est;
} m17hd_enc_mem_t;

typedef struct {
	uint32_t calls, frames;		// voice: transmissions, 40 ms frames
	uint32_t bursts;		// data
	uint32_t underruns;		// voice frames sent as silence because the encoder was late
	uint32_t late;			// 20 ms blocks whose encoding took 10 ms or more
	m17hd_time_t encode;		// one 20 ms block
	m17hd_time_t build;		// one frame's channel code
} m17hd_tx_stats_t;

// ---- radio task, with the engine idle ----
void m17hd_tx_voice(uint64_t own, uint64_t dst);	// the next transmission is a voice call
// ... or n coded frames of 46 bytes; bit i of headers (first bit first) says frame i is a header. The memory stays the
// caller's and must not change until the transmission is over
void m17hd_tx_burst(const uint8_t *frames, const uint8_t *headers, uint8_t n);

// ---- the engine's hook (the provider's task) ----
// The next 48 bytes on air. stop: the operator let go, or the burst is cancelled. False: the end was already sent
bool m17hd_tx_frame(uint8_t out[48], bool stop, void *ctx);

// ---- the audio task (m17Voice.c owns the microphone, the levels and the queue's indexes) ----
void m17hd_tx_encoder(m17hd_enc_mem_t *mem);			// a call's first block
void m17hd_tx_encode(const int16_t *pcm, uint8_t slot);		// slot: 0-3 in the queue, or M17HD_TX_DISCARD
#define M17HD_TX_DISCARD	0xFFu

const m17hd_tx_stats_t *m17hd_tx_stats(void);
#endif
#endif
