// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link Phase 22C (overlay 1300): the radio's side of the Audio Test in the UI simulator. It stands in for
// core/m17/m17Voice.c's diag path (grant on an idle M17 channel, release, preemption by PTT or a call) and for the
// audio task, which it runs from the UI tick: one 20 ms block for each 20 ms the simulator's clock advanced. The
// microphone is synthetic (a vowel-like tone at about -20 dBFS); nothing here opens a real device.
//
// Gallery fixtures, the environment variable M17L_ATEST_SIM (the simulator's only):
//   loud     the synthetic voice clips (peaks over full scale), for the saturation warning
//   quiet    about -46 dBFS
//   silent   digital silence
//   busy     every request is refused as busy (a call or another owner holds the audio path)
//   nomic    this radio has no local microphone route (the test signal still works)
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include "config.h"
#include "hal_audio.h"
#include "hal_time.h"
#include "m17/m17Voice.h"
#include "radio/radio.h"
#include "radio/radio_m17.h"
#include "ui/ui_nav.h"
#include "c2fx.h"
#include "c2x1600.h"

static bool want, on, mic, route;
static uint8_t refused;
static m17_voice_diag_block_t fn;
static void *fn_ctx;
static uint32_t last_ms, phase;
static uint32_t us_extra;

// The codec workspace, as radio_m17.c's static_codec
static struct {
	c2fx_scratch_t scratch;
	c2x1600_dec_t dec;
	union {
		uint64_t align;
		c2fx_enc_t enc;
		c2x1600_enc_t enc1600;
	} tx;
} codec;

void radio_m17_atest_codec(void **scratch, void **dec1600, void **enc)
{
	*scratch = &codec.scratch;
	*dec1600 = &codec.dec;
	*enc = &codec.tx;
}

uint32_t hal_micros(void)
{
	return hal_millis() * 1000u + (us_extra += 37u);
}

// The codec port's cycle counter (core/mbe/m17_codec_port.c): not counted here
uint32_t hal_cycles(void)
{
	return 0;
}

static bool fixture(const char *name)
{
	const char *e = getenv("M17L_ATEST_SIM");
	return e != NULL && strcmp(e, name) == 0;
}

static bool session(void)
{
	return (ui_view()->m17.flags & RADIO_M17_ON) != 0;
}

int m17VoiceDiagRequest(bool with_mic, m17_voice_diag_block_t f, void *ctx)
{
	if (f == NULL)
		return M17_DIAG_R_BUSY;
	if (!session())
		return M17_DIAG_R_NO_SESSION;
	if (want || on || fixture("busy"))
		return M17_DIAG_R_BUSY;
	if (with_mic && fixture("nomic"))
		return M17_DIAG_R_NO_MIC;
	refused = M17_DIAG_R_NONE;
	fn = f;
	fn_ctx = ctx;
	mic = with_mic;
	route = want = true;
	return M17_DIAG_R_NONE;
}

void m17VoiceDiagRelease(void)
{
	route = want = false;
}

bool m17VoiceDiagActive(void)
{
	return want || on;
}

uint8_t m17VoiceDiagRefused(void)
{
	return refused;
}

bool m17VoiceDiagHasMic(void)
{
	return !fixture("nomic");
}

static void take_back(uint8_t why)
{
	route = want = on = false;
	refused = why;
}

// A vowel-like synthetic voice: 140 Hz and its harmonics, 400 ms on and 200 ms off
static void synth(int16_t *out)
{
	for (unsigned i = 0; i < AUDIO_BLOCK_SAMPLES; i++, phase++) {
		double t = phase / 8000.0, a = (phase % 4800u) < 3200u ? 2600.0 : 0.0;
		a *= fixture("loud") ? 24.0 : fixture("quiet") ? 0.05 : fixture("silent") ? 0.0 : 1.0;
		double v = sin(2 * M_PI * 140 * t) + 0.6 * sin(2 * M_PI * 280 * t) + 0.35 * sin(2 * M_PI * 700 * t) +
			   0.2 * sin(2 * M_PI * 1100 * t);
		v *= a;
		out[i] = (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v);
	}
}

// The radio task's poll and the audio task, from the UI tick
void m17l_atest_sim_poll(uint32_t now)
{
	const radio_view_t *v = ui_view();
	int16_t raw[AUDIO_BLOCK_SAMPLES], spk[AUDIO_BLOCK_SAMPLES];

	if (on && (v->state == RS_TX || !session()))
		take_back(M17_DIAG_R_PREEMPTED);
	if (!want) {
		on = false;
		last_ms = now;
		return;
	}
	if (!on) {
		if (v->state == RS_TX) {
			take_back(M17_DIAG_R_BUSY);
			return;
		}
		on = true;
		last_ms = now;
		return;
	}
	while (now - last_ms >= AUDIO_BLOCK_MS) {
		last_ms += AUDIO_BLOCK_MS;
		if (!route)
			continue;
		if (mic)
			synth(raw);
		(void)fn(mic ? raw : NULL, mic ? raw : NULL, spk, fn_ctx);
	}
}
