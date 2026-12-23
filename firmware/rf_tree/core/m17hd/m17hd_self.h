// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3 laboratory: the whole HD chain, sending and receiving, inside the radio and without its transmitter
// (CONFIG_M17LINK_HD_SELF, docs/fp3/HD_LAB.md). A synthetic second of sound is encoded with IMBE, put in HD voice frames in
// memory, received by the radio's own receiver and compared; a text goes through HD DATA the same way, with one frame
// lost and sent again. Nothing is recorded, sent or kept.
//
// The memory is lent (the shared block); the work runs in steps of one frame on the audio task, where the codec and the
// decoders run in a call, so the times and the stack are the real ones. A step never blocks.
#ifndef M17HD_SELF_H
#define M17HD_SELF_H

#include "config.h"
#if CONFIG_M17LINK_HD_SELF
#include "../mbe/mbe_est.h"
#include "m17hd_data.h"
#include "m17hd_voice.h"

#define M17HD_SELF_FRAMES	50u		// codec frames: one second
#define M17HD_SELF_BITS_CRC	0x4C7D356Du	// the same on every processor: integer arithmetic only
#define M17HD_SELF_PCM_CRC	0x7E1E75E5u

typedef struct {
	uint16_t step;
	uint32_t w[5];			// the synthetic signal's state (wave_t)
	uint32_t crc;
	uint8_t bits[M17HD_SELF_FRAMES][M17HD_IMBE_BYTES];
	int16_t pcm[AUDIO_BLOCK_SAMPLES];	// or a frame's 192 soft values
	union {
		struct {
			m17hd_codec_mem_t c;
			mbe_est_state_t est;
		} codec;
		struct {
			m17hd_rx_t rx;
			hdm_rx_t to;
			hdm_tx_t from;
			hdm_scratch_t s;
			m17hd_data_work_t work;
			hdm_hdr_t h, answer;
			uint8_t voices, wrong;	// codec frames that came back; that differ
			bool named, ended, taken, answered;
			uint8_t round, k, n;
		} air;
	} u;
} m17hd_self_mem_t;

enum { M17HD_SELF_ENC = 1, M17HD_SELF_DEC = 2, M17HD_SELF_VOICE = 4, M17HD_SELF_DATA = 8, M17HD_SELF_ALL = 15 };

typedef struct {
	bool running, done;
	uint8_t pass;			// M17HD_SELF_* whose result is right
	uint8_t percent;
	uint32_t enc_us, dec_us, voice_us, data_us;	// the longest single step: per 20 ms, 20 ms, 40 ms, 40 ms of air time
	uint32_t enc_mean_us, dec_mean_us, voice_mean_us, data_mean_us;
	uint32_t bits_crc, pcm_crc;
	uint32_t stack_free;		// of the task it ran on: the least it ever had
} m17hd_self_t;

void m17hd_self_start(m17hd_self_mem_t *m);	// m: zeroed; not while it runs
bool m17hd_self_step(void);			// one step; false: finished (or never started), the memory is not used again
void m17hd_self_stop(void);			// give up; no step may be running
const m17hd_self_t *m17hd_self(void);
#endif
#endif
