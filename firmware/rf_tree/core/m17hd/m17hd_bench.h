// SPDX-License-Identifier: MIT
// DM32-M17-Link research: the HD codec and channel decoder timed on the radio (CONFIG_M17LINK_HD_BENCH). Local: a
// synthetic waveform goes through the IMBE encoder and decoder and is thrown away; nothing is recorded or sent. The
// checksums are the same on every processor, so they also say whether the radio computes what this repository's host
// tests compute. Kept out of the first receive image: the encoder is linked only with this switch.
#ifndef M17HD_BENCH_H
#define M17HD_BENCH_H
#include "config.h"
#if CONFIG_M17LINK_HD_RX && CONFIG_M17LINK_HD_BENCH
#include "../mbe/mbe_est.h"
#include "m17hd_voice.h"
#define M17HD_BENCH_FRAMES	50u
typedef struct {
	m17hd_codec_mem_t c;
	mbe_est_state_t est;
	uint8_t bits[M17HD_BENCH_FRAMES][M17HD_IMBE_BYTES];
	int16_t pcm[AUDIO_BLOCK_SAMPLES];
} m17hd_bench_mem_t;
typedef struct {
	bool done, vit_ok;
	uint32_t enc_max, enc_mean, dec_max, dec_mean, vit_max, vit_mean;	// hal_cycles
	uint32_t cycles_per_ms;
	uint32_t bits_crc, pcm_crc;
	uint32_t stack_free;		// of the task it ran on, after it
} m17hd_bench_t;
extern m17hd_bench_t m17hd_bench;
// The audio task, holding Codec 2's workspace; work: an idle Viterbi workspace, NULL skips that part
void m17hd_bench_run(m17hd_bench_mem_t *m, m17hd_work_t *work);
#endif
#endif
