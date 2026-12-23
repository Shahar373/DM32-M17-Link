// SPDX-License-Identifier: MIT
// DM32-M17-Link research: received HD voice to the speaker: the queue, the IMBE decoder and its PCM stream.
//
// The decoder has no memory of its own: it works in Codec 2's static workspace (core/radio/radio_m17.c). A session
// receives M17 and HD voice on one channel, one call after the other, so one decoder runs at a time, and the claim that
// M17's voice path already has for its codec bench (m17VoiceBenchEnter) says whose turn it is. Codec 2's decoder is
// initialized again after it, as after the bench.
#ifndef M17HD_VOICE_H
#define M17HD_VOICE_H

#include "config.h"
#if CONFIG_M17LINK_HD_RX
#include "hal_audio.h"
#include "../mbe/imbe.h"
#include "m17hd_air.h"

#define M17HD_VOICE_PRIME	4u	// codec frames queued before a call is heard (two air frames), as M17's
#define M17HD_VOICE_LEAD	1u	// silent blocks after that

// The decoder's kept state and scratch: overlaid on Codec 2's workspace
typedef struct {
	imbe_dec_state_t st;
	mbe_params_t pr;
	mbe_state_t ms;
	mbe_frame_t prev, cur;
	int32_t buf[MBE_BUF_WORDS];
} m17hd_codec_mem_t;

typedef struct {
	uint32_t calls;		// calls that were heard
	uint32_t frames;	// codec frames decoded and played
	uint32_t concealed;	// blocks the decoder filled for a lost frame
	uint32_t underruns;	// blocks with nothing queued in a call
	uint32_t dropped;	// frames not queued: no room
	uint32_t busy;		// polls that waited for Codec 2's workspace
	uint32_t late;		// decodes of 20 ms or more: each a missed audio deadline
	m17hd_time_t decode;	// one 20 ms codec frame
} m17hd_voice_stats_t;

const m17hd_hooks_t *m17hd_voice_hooks(void);
void m17hd_imbe_map(imbe_mem_t *d, m17hd_codec_mem_t *m);
void m17hd_voice_init(const hal_audio_t *audio);
void m17hd_voice_begin(m17hd_entry_t *queue);
void m17hd_voice_end(void);				// the stream stops, the workspace is Codec 2's again
// Radio task, every tick. workspace: Codec 2's static memory. True: HD holds the audio path and the workspace, so M17's
// voice path is not polled
bool m17hd_voice_poll(m17hd_codec_mem_t *workspace);
#if CONFIG_M17LINK_HD_TX
void m17hd_voice_halt(void);		// radio task: we transmit. What is queued is dropped, the workspace is free
#endif
bool m17hd_voice_streaming(void);
#if CONFIG_M17LINK_HD_SERIAL
// Host link task: received calls for a computer (docs/fp3/HD_VOICE_SERIAL.md), read from the speaker's own queue without taking anything from it
#define M17HD_TAP_BODY	30u
void m17hd_voice_tap(bool on);
unsigned m17hd_voice_tap_take(uint8_t *out, uint32_t now_ms);	// the next message without its CRC, 0: none
#endif
void m17hd_voice_set_mixer(bool (*mix)(int16_t *spk));	// beeps, as m17VoiceSetMixer
void m17hd_voice_set_gain(uint16_t q8);
const m17hd_voice_stats_t *m17hd_voice_stats(void);
void m17hd_voice_block(const int16_t *mic, int16_t *spk, void *ctx);	// the audio callback (for tests)
#endif
#endif
