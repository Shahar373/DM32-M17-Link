// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link Phase 22C (overlay 1300, CONFIG_M17LINK_AUDIO_TEST): the Audio Test screens, under Tools > M17Link.
// A local self-test of the radio's own audio: the microphone level, a short RAM-only recording (uncoded, Codec 2 3200
// or 1600) and its playback through the speaker. Nothing is transmitted and nothing is stored: every action starts
// from a key press, recording and playback never overlap, and leaving the menu wipes the recording.
//
// The screens only drive m17link_apps/m17l_atest (the owner of the test's state) and read its view. The audio path is
// the M17 voice path's (core/m17/m17Voice.h, m17VoiceDiagRequest): the radio task grants it only while no
// transmission, call or beep holds it, and PTT, a received call or a mode change take it back at once.
#include "config.h"

#if CONFIG_M17LINK_AUDIO_TEST
#include <string.h>
#include "board.h"
#include "hal_time.h"
#include "ui/ui_nav.h"
#include "ui/ui_screens.h"
#include "ui/fmt.h"
#include "ui/i18n.h"
#include "ui/gfx.h"
#include "m17/m17Voice.h"
#include "radio/radio_m17.h"
#include "../../m17link_apps/m17l_atest.h"

#if M17L_ATEST_LEVEL < 1 || M17L_ATEST_LEVEL > 3
#error "CONFIG_M17LINK_AUDIO_TEST sets M17L_ATEST_LEVEL to 1, 2 or 3 (config/features.mk)"
#endif

static m17l_atest_t at;			// zero at boot; the UI task's (the audio task's in READY .. PLAYING)
static m17l_atest_ops_t at_ops;
static uint8_t at_src;			// M17L_AT_SRC_*: the input of the next action
static bool at_fix;			// 1600 playback: the start-up frame decoded as silence (off: as recorded)
static bool at_entered;
static uint8_t run_action;		// M17L_AT_ACT_* the action screen was opened for
static uint32_t at_drawn_ms;

// ------------------------------------------------------------------------------- the integrator's side (ops)

static bool at_block(const int16_t *raw, const int16_t *pcm, int16_t *spk, void *ctx)
{
	(void)ctx;
	return m17l_atest_block(&at, raw, pcm, spk);
}

static int at_err(uint8_t r)
{
	switch (r) {
	case M17_DIAG_R_NONE: return 0;
	case M17_DIAG_R_NO_SESSION: return -(int)M17L_AT_E_NO_SESSION;
	case M17_DIAG_R_NO_MIC: return -(int)M17L_AT_E_NO_MIC;
	case M17_DIAG_R_PREEMPTED: return -(int)M17L_AT_E_PREEMPTED;
	default: return -(int)M17L_AT_E_BUSY;
	}
}

static int op_acquire(void *ctx, bool mic)
{
	(void)ctx;
	return at_err((uint8_t)m17VoiceDiagRequest(mic, at_block, NULL));
}

static void op_release(void *ctx)
{
	(void)ctx;
	m17VoiceDiagRelease();
}

static bool op_active(void *ctx)
{
	(void)ctx;
	return m17VoiceDiagActive();
}

static int op_refused(void *ctx)
{
	(void)ctx;
	return at_err(m17VoiceDiagRefused());
}

static uint32_t op_ms(void *ctx)
{
	(void)ctx;
	return hal_millis();
}

static uint32_t op_us(void *ctx)
{
	(void)ctx;
	return hal_micros();
}

static void op_counts(void *ctx, uint32_t *late, uint32_t *dropped)
{
	audio_stream_stats_t s;

	(void)ctx;
	memset(&s, 0, sizeof s);
	if (board.audio != NULL && board.audio->stream_stats != NULL)
		board.audio->stream_stats(&s);
	*late = s.late;
	*dropped = s.dropped;
}

static void at_ops_fill(void)
{
	memset(&at_ops, 0, sizeof at_ops);
	at_ops.acquire = op_acquire;
	at_ops.release = op_release;
	at_ops.active = op_active;
	at_ops.refused = op_refused;
	at_ops.now_ms = op_ms;
	at_ops.now_us = op_us;
	at_ops.stream_counts = op_counts;
	at_ops.has_mic = m17VoiceDiagHasMic();
#if M17L_ATEST_LEVEL >= 3
	// The voice path's static codec workspace, lent while the test holds the codec (CODEC_DIAG). c2fx's decoder leads
	// the 1600 decoder, and the 3200 and 1600 encoders share one reservation: one runs at a time
	void *sc, *dec, *enc;
	radio_m17_atest_codec(&sc, &dec, &enc);
	at_ops.codec.scratch = (c2fx_scratch_t *)sc;
	at_ops.codec.dec1600 = (c2x1600_dec_t *)dec;
	at_ops.codec.dec3200 = &at_ops.codec.dec1600->fx;
	at_ops.codec.enc3200 = (c2fx_enc_t *)enc;
	at_ops.codec.enc1600 = (c2x1600_enc_t *)enc;
#endif
}

// ------------------------------------------------------------------------------------------------- words

static const char *kind_name(unsigned k)
{
	switch (k) {
	case M17L_AT_KIND_ALAW: return TR(M17AT_KIND_ALAW, "Original (A-law, 8 bit)");
	case M17L_AT_KIND_PCM16: return TR(M17AT_KIND_PCM16, "Original (PCM, 16 bit)");
	case M17L_AT_KIND_C3200: return TR(M17AT_KIND_3200, "Codec 2 3200");
	case M17L_AT_KIND_C1600: return TR(M17AT_KIND_1600, "Codec 2 1600");
	default: return TR(M17AT_KIND_NONE, "None");
	}
}

static const char *err_text(unsigned e)
{
	switch (e) {
	case M17L_AT_E_BUSY: return TR(M17AT_ERR_BUSY, "The audio is busy. Try again when the radio is idle.");
	case M17L_AT_E_NO_SESSION: return TR(M17AT_ERR_SESSION, "Select an M17 channel first.");
	case M17L_AT_E_NO_MIC: return TR(M17AT_ERR_MIC, "No local microphone route. Use the test signal.");
#if CONFIG_M17LINK_HD_DATA
	case M17L_AT_E_NO_MEMORY: return TR(M17HS_ATEST_MEMORY, "HD data reception or its self-test has the memory. Turn it off first.");
#else
	case M17L_AT_E_NO_MEMORY: return TR(M17AT_ERR_MEMORY, "Not enough memory for this mode.");
#endif
	case M17L_AT_E_CODEC: return TR(M17AT_ERR_CODEC, "The codec is not available.");
	case M17L_AT_E_EMPTY: return TR(M17AT_ERR_EMPTY, "The recording was too short.");
	case M17L_AT_E_TIMEOUT: return TR(M17AT_ERR_TIMEOUT, "No audio arrived. The test stopped.");
	case M17L_AT_E_PREEMPTED: return TR(M17AT_ERR_PREEMPT, "Stopped for PTT, a call or a mode change.");
	case M17L_AT_E_DISABLED: return TR(M17AT_ERR_OFF, "Not in this build.");
	default: return TR(M17AT_ERR_STATE, "Not possible now.");
	}
}

static const char *state_text(unsigned s)
{
	switch (s) {
	case M17L_AT_ACQUIRING: return TR(M17AT_ST_ACQ, "Waiting for the audio path");
	case M17L_AT_READY: return TR(M17AT_ST_READY, "Starting");
	case M17L_AT_METER: return TR(M17AT_ST_METER, "Measuring");
	case M17L_AT_RECORDING: return TR(M17AT_ST_REC, "Recording");
	case M17L_AT_PROCESSING: return TR(M17AT_ST_PROC, "Processing");
	case M17L_AT_RECORDED: return TR(M17AT_ST_DONE, "Recording ready");
	case M17L_AT_PLAYING: return TR(M17AT_ST_PLAY, "Playing");
	case M17L_AT_STOPPING: return TR(M17AT_ST_STOP, "Stopping");
	case M17L_AT_ERROR: return TR(M17AT_ST_ERROR, "Error");
	default: return TR(M17AT_ST_IDLE, "Idle");
	}
}

// -12.3 (tenths of a dB); -99.9 and below as "--"
static void sb_db10(sbuf_t *b, int v)
{
	if (v <= -999) {
		sb_str(b, "--");
		return;
	}
	if (v < 0) {
		sb_chr(b, '-');
		v = -v;
	}
	sb_u32(b, (uint32_t)v / 10u, 1);
	sb_chr(b, '.');
	sb_u32(b, (uint32_t)v % 10u, 1);
}

// 4.2 s
static void sb_secs(sbuf_t *b, uint32_t ms)
{
	sb_u32(b, ms / 1000u, 1);
	sb_chr(b, '.');
	sb_u32(b, (ms % 1000u) / 100u, 1);
	sb_str(b, " s");
}

static bool running(unsigned s)
{
	return s == M17L_AT_ACQUIRING || s == M17L_AT_READY || s == M17L_AT_METER || s == M17L_AT_RECORDING ||
	       s == M17L_AT_PROCESSING || s == M17L_AT_PLAYING || s == M17L_AT_STOPPING;
}

// ------------------------------------------------------------------------------------------------ the menu

enum { R_METER, R_ORIG, R_3200, R_1600, R_PLAY, R_STATS, R_CLEAR, R_INPUT, R_FIX, R_EXIT, R_COUNT };
static uint8_t rows[R_COUNT], nrows;

// The uncoded recording: 16-bit PCM when the pool holds a second of it, else A-law (shown as such)
static unsigned orig_kind(void)
{
	return m17l_atest_capacity_ms(M17L_AT_KIND_PCM16) >= 1000u ? M17L_AT_KIND_PCM16 : M17L_AT_KIND_ALAW;
}

static uint16_t at_count(void)
{
	nrows = 0;
	rows[nrows++] = R_METER;
#if M17L_ATEST_LEVEL >= 2
	rows[nrows++] = R_ORIG;
#endif
#if M17L_ATEST_LEVEL >= 3
	rows[nrows++] = R_3200;
	rows[nrows++] = R_1600;
#endif
#if M17L_ATEST_LEVEL >= 2
	rows[nrows++] = R_PLAY;
#endif
	rows[nrows++] = R_STATS;
#if M17L_ATEST_LEVEL >= 2
	rows[nrows++] = R_CLEAR;
#endif
	rows[nrows++] = R_INPUT;
#if M17L_ATEST_LEVEL >= 3
	rows[nrows++] = R_FIX;
#endif
	rows[nrows++] = R_EXIT;
	return nrows;
}

static void at_item(uint16_t i, ui_item_t *it)
{
	m17l_atest_view_t v;
	sbuf_t b;

	if (i >= nrows)
		return;
	m17l_atest_view(&at, &v);
	sb_init(&b, it->value, sizeof it->value);
	switch (rows[i]) {
	case R_METER:
		str_copy(it->label, sizeof it->label, TR(M17AT_ROW_METER, "Microphone level"));
		break;
	case R_ORIG:
		str_copy(it->label, sizeof it->label, TR(M17AT_ROW_ORIG, "Original recording"));
		sb_str(&b, orig_kind() == M17L_AT_KIND_PCM16 ? "PCM " : "A-law ");
		sb_secs(&b, m17l_atest_capacity_ms(orig_kind()));
		break;
	case R_3200:
	case R_1600: {
		unsigned k = rows[i] == R_3200 ? M17L_AT_KIND_C3200 : M17L_AT_KIND_C1600;
		str_copy(it->label, sizeof it->label, kind_name(k));
		sb_secs(&b, m17l_atest_capacity_ms(k));
		break;
	}
	case R_PLAY:
		str_copy(it->label, sizeof it->label, TR(M17AT_ROW_PLAY, "Playback"));
		if (v.has_take) {
			sb_str(&b, v.kind == M17L_AT_KIND_C3200 ? "3200 " : v.kind == M17L_AT_KIND_C1600 ? "1600 " :
				v.kind == M17L_AT_KIND_PCM16 ? "PCM " : "A-law ");
			sb_secs(&b, v.rec_ms);
		} else {
			sb_str(&b, TR(M17AT_VALUE_NO_REC, "No recording"));
			it->flags |= UI_ITEM_DIM;
		}
		break;
	case R_STATS:
		str_copy(it->label, sizeof it->label, TR(M17AT_ROW_STATS, "Audio statistics"));
		break;
	case R_CLEAR:
		str_copy(it->label, sizeof it->label, TR(M17AT_ROW_CLEAR, "Clear recording"));
		if (!v.has_take)
			it->flags |= UI_ITEM_DIM;
		break;
	case R_INPUT:
		str_copy(it->label, sizeof it->label, TR(M17AT_ROW_INPUT, "Input"));
		sb_str(&b, at_src == M17L_AT_SRC_MIC ? TR(M17AT_VALUE_MIC, "Microphone") :
			TR(M17AT_VALUE_SIGNAL, "Test signal"));
		if (!v.has_mic)
			it->flags |= UI_ITEM_DIM;
		break;
	case R_FIX:
		str_copy(it->label, sizeof it->label, TR(M17AT_ROW_FIX, "1600 start-up click fix"));
		sb_str(&b, at_fix ? TR(M17AT_VALUE_ON, "On") : TR(M17AT_VALUE_OFF, "Off"));
		break;
	default:
		str_copy(it->label, sizeof it->label, TR(M17AT_ROW_EXIT, "Exit"));
		break;
	}
}

static void at_failed(int rc)
{
	if (rc < 0)
		ui_toast(err_text((unsigned)-rc));
}

static void at_select(uint16_t i, bool hold)
{
	int rc = 0;

	(void)hold;
	if (i >= nrows)
		return;
	switch (rows[i]) {
	case R_METER:
		rc = m17l_atest_meter(&at, (m17l_atest_source_t)at_src);
		break;
#if M17L_ATEST_LEVEL >= 2
	case R_ORIG:
		rc = m17l_atest_record(&at, orig_kind(), (m17l_atest_source_t)at_src);
		break;
#endif
#if M17L_ATEST_LEVEL >= 3
	case R_3200:
		rc = m17l_atest_record(&at, M17L_AT_KIND_C3200, (m17l_atest_source_t)at_src);
		break;
	case R_1600:
		rc = m17l_atest_record(&at, M17L_AT_KIND_C1600, (m17l_atest_source_t)at_src);
		break;
#endif
#if M17L_ATEST_LEVEL >= 2
	case R_PLAY:
		rc = m17l_atest_play(&at, at_fix ? M17L_AT_OPT_NEUTRAL_FIRST : 0u);
		break;
	case R_CLEAR:
		rc = m17l_atest_clear(&at);
		if (rc == 0)
			ui_toast(TR(M17AT_TOAST_CLEARED, "Recording cleared"));
		at_failed(rc);
		ui_dirty();
		return;
#endif
	case R_STATS:
		ui_push(SCR_M17A_ATEST_STATS, 0);
		return;
	case R_INPUT:
		if (!at_ops.has_mic) {
			at_src = M17L_AT_SRC_TEST;
			ui_toast(err_text(M17L_AT_E_NO_MIC));
		} else {
			at_src = at_src == M17L_AT_SRC_MIC ? M17L_AT_SRC_TEST : M17L_AT_SRC_MIC;
		}
		ui_dirty();
		return;
	case R_FIX:
		at_fix = !at_fix;
		ui_dirty();
		return;
	default:
		ui_pop();
		return;
	}
	if (rc < 0) {
		m17l_atest_cancel(&at);	// a refusal leaves nothing held: back to IDLE or RECORDED
		at_failed(rc);
		ui_dirty();
		return;
	}
	run_action = rows[i] == R_METER ? M17L_AT_ACT_METER : rows[i] == R_PLAY ? M17L_AT_ACT_PLAY : M17L_AT_ACT_RECORD;
	ui_push(SCR_M17A_ATEST_RUN, 0);
}

static const char *at_body(void)
{
	return TR(M17AT_BODY, "This test is local. Nothing is transmitted or saved.");
}

static void at_enter(void)
{
	at_ops_fill();
	at_src = at_ops.has_mic ? M17L_AT_SRC_MIC : M17L_AT_SRC_TEST;
	at_entered = m17l_atest_enter(&at, &at_ops) == 0;
}

// Every way out (BACK, Home, a screen that replaces this one): stop, give the audio path back, wipe the recording
static void at_leave(void)
{
	m17l_atest_leave(&at);
	at_entered = false;
}

const ui_scr_def_t m17a_atest_screen = {
	.name = "m17a-atest", .flags = SF_LIST, .prefix = TRN(M17AT_TITLE, "Audio Test"),
	.hint = TRN(HINT_BACK, "Back"), .count = at_count, .item = at_item, .select = at_select, .body = at_body,
	.enter = at_enter, .leave = at_leave,
};

// --------------------------------------------------------------------------------------------- the action

// A segmented level bar: 30 segments of 2 dB, -60 .. 0 dBFS; the hold mark; the top 3 dB in the warning color
static void level_bar(int x, int y, int w, int h, int db10, int hold10)
{
	const int n = 30;
	int seg = w / n;
	int lit = db10 <= -600 ? 0 : (db10 + 600) / 20;

	if (seg < 2)
		seg = 2;
	for (int i = 0; i < n; i++) {
		color_t c = i < lit ? (i >= n - 2 ? ui_col.warn : ui_col.rx) : ui_col.line;
		gfx_fill(x + i * seg, y, seg - 1, h, c);
	}
	if (hold10 > -600) {
		int hi = (hold10 + 600) / 20;
		if (hi > n - 1)
			hi = n - 1;
		gfx_fill(x + hi * seg, y - 2, seg - 1, h + 4, ui_col.focus);
	}
}

#if M17L_ATEST_LEVEL >= 2
static void progress_bar(int x, int y, int w, int h, uint32_t pos, uint32_t total)
{
	gfx_rect(x, y, w, h, ui_col.dim);
	if (total != 0) {
		uint32_t f = pos >= total ? (uint32_t)(w - 2) : (uint32_t)(w - 2) * pos / total;
		gfx_fill(x + 1, y + 1, (int)f, h - 2, ui_col.rx);
	}
}
#endif

static int line(int y, const char *s, color_t c)
{
	gfx_text(ui_layout.small, 4, y, s, c);
	return y + ui_layout.small->h + 2;
}

/* A message that may not fit one line (errors and warnings; a translation can be longer): word-wrapped at spaces, so a
 * UTF-8 character is never split. A single word wider than the screen is drawn as it is. */
static int wrapped(int y, const char *s, color_t c)
{
	char l[64];
	const int max_w = gfx_width() - 8;

	while (*s != '\0') {
		size_t n = 0, fit = 0;
		while (s[n] != '\0' && n < sizeof l - 1) {
			size_t e = n;
			while (s[e] != '\0' && s[e] != ' ' && e < sizeof l - 1)
				e++;
			memcpy(l, s, e);
			l[e] = '\0';
			if (fit != 0 && gfx_text_width(ui_layout.small, l) > max_w)
				break;
			fit = n = e;
			if (s[n] == ' ')
				n++;
		}
		if (fit == 0)
			fit = n;
		memcpy(l, s, fit);
		l[fit] = '\0';
		y = line(y, l, c);
		s += fit;
		while (*s == ' ')
			s++;
	}
	return y;
}

static void run_draw(void)
{
	m17l_atest_view_t v;
	char t[64];
	sbuf_t b;
	const char *title;

	m17l_atest_view(&at, &v);
	if (v.action == M17L_AT_ACT_NONE)
		v.action = run_action;	// the action is over: its screen stays as it was, with the end state
	title = v.action == M17L_AT_ACT_METER ? TR(M17AT_ROW_METER, "Microphone level") :
		v.action == M17L_AT_ACT_PLAY ? TR(M17AT_ROW_PLAY, "Playback") : TR(M17AT_TITLE_REC, "Recording");
	gfx_clear(ui_col.bg);
	int y = ui_draw_top(ui_view(), &ui_st, title, NULL) + 4;
	int w = gfx_width() - 8;

	if (v.action != M17L_AT_ACT_METER) {
		sb_init(&b, t, sizeof t);
		sb_str(&b, TR(M17AT_LABEL_MODE, "Mode: "));
		sb_str(&b, kind_name(v.kind));
		y = line(y, t, ui_col.fg);
		if (v.action == M17L_AT_ACT_PLAY && v.kind == M17L_AT_KIND_C1600) {
			y = line(y, v.neutral_first ? TR(M17AT_FIX_ON, "Start-up click fix: on") :
				TR(M17AT_FIX_OFF, "Start-up click fix: off (as received)"), ui_col.dim);
		}
	}
	if (v.action != M17L_AT_ACT_PLAY) {
		sb_init(&b, t, sizeof t);
		sb_str(&b, TR(M17AT_LABEL_INPUT, "Input: "));
		sb_str(&b, v.source == M17L_AT_SRC_MIC ? TR(M17AT_VALUE_MIC, "Microphone") :
			TR(M17AT_VALUE_SIGNAL, "Test signal"));
		y = line(y, t, ui_col.fg);
	}
	sb_init(&b, t, sizeof t);
	sb_str(&b, TR(M17AT_LABEL_STATE, "State: "));
	sb_str(&b, state_text(v.state));
	y = line(y, t, v.state == M17L_AT_ERROR ? ui_col.warn : ui_col.fg);
	if (v.state == M17L_AT_ERROR)
		y = wrapped(y, err_text(v.err), ui_col.warn);
	y += 4;

	if (v.action == M17L_AT_ACT_METER || v.action == M17L_AT_ACT_RECORD) {
		level_bar(4, y, w, 14, v.peak_db10, v.hold_db10);
		y += 20;
		sb_init(&b, t, sizeof t);
		sb_str(&b, TR(M17AT_LABEL_PEAK, "Peak "));
		sb_db10(&b, v.peak_db10);
		sb_str(&b, " dBFS");
		y = line(y, t, ui_col.fg);
		sb_init(&b, t, sizeof t);
		sb_str(&b, TR(M17AT_LABEL_RMS, "RMS "));
		sb_db10(&b, v.rms_db10);
		sb_str(&b, " dBFS");
		y = line(y, t, ui_col.fg);
		if (v.source == M17L_AT_SRC_MIC) {
			sb_init(&b, t, sizeof t);
			sb_str(&b, TR(M17AT_LABEL_RAW, "Raw peak "));
			sb_db10(&b, v.raw_peak_db10);
			sb_str(&b, " dBFS");
			y = line(y, t, ui_col.dim);
		}
		sb_init(&b, t, sizeof t);
		sb_str(&b, TR(M17AT_LABEL_CLIP, "Clipped samples: "));
		sb_u32(&b, v.meter_clipped, 1);
		y = line(y, t, v.meter_clipped ? ui_col.warn : ui_col.fg);
		sb_init(&b, t, sizeof t);
		sb_str(&b, TR(M17AT_LABEL_SAMPLES, "Samples: "));
		sb_u32(&b, v.meter_samples, 1);
		sb_str(&b, "  ");
		sb_secs(&b, v.meter_samples / 8u);
		y = line(y, t, ui_col.dim);
		if (v.saturated)
			y = wrapped(y, TR(M17AT_WARN_SAT, "The input is too loud"), ui_col.warn);
	}
#if M17L_ATEST_LEVEL >= 2
	if (v.action == M17L_AT_ACT_RECORD) {
		sb_init(&b, t, sizeof t);
		sb_str(&b, TR(M17AT_LABEL_ELAPSED, "Recorded "));
		sb_secs(&b, v.rec_ms);
		sb_str(&b, TR(M17AT_LABEL_OF, " of "));
		sb_secs(&b, v.cap_ms);
		y = line(y + 2, t, ui_col.fg);
		progress_bar(4, y, w, 10, v.rec_ms, v.cap_ms);
		y += 14;
		sb_init(&b, t, sizeof t);
		sb_str(&b, TR(M17AT_LABEL_MEMORY, "Memory: "));
		sb_u32(&b, v.pool_used, 1);
		sb_str(&b, " / ");
		sb_u32(&b, v.pool_bytes, 1);
		sb_str(&b, TR(M17AT_LABEL_BYTES, " bytes"));
		y = line(y, t, ui_col.dim);
	} else if (v.action == M17L_AT_ACT_PLAY) {
		sb_init(&b, t, sizeof t);
		sb_secs(&b, v.play_ms);
		sb_str(&b, " / ");
		sb_secs(&b, v.play_total_ms);
		y = line(y, t, ui_col.fg);
		progress_bar(4, y, w, 10, v.play_ms, v.play_total_ms);
		y += 14;
		sb_init(&b, t, sizeof t);
		sb_str(&b, TR(M17AT_LABEL_OUT, "Output peak "));
		sb_db10(&b, v.out_peak_db10);
		sb_str(&b, " dBFS");
		y = line(y, t, ui_col.dim);
		if (v.out_clipped != 0)
			y = wrapped(y, TR(M17AT_WARN_OUT, "The playback clipped"), ui_col.warn);
	}
#endif
	(void)y;
	ui_draw_bottom(&ui_st, running(v.state) ? TR(M17AT_HINT_RUN, "OK stop  Back cancel") :
		TR(M17AT_HINT_DONE, "OK or Back for the menu"));
	ui_draw_banner(&ui_st);
}

static bool run_key(const input_event_t *ev)
{
	if (ev->gesture != GESTURE_PRESS)
		return ev->action == ACT_SELECT;	// a held or repeated OK does nothing (no second action)
	if (ev->action == ACT_SELECT) {
		m17l_atest_view_t v;

		m17l_atest_view(&at, &v);
		if (running(v.state))
			m17l_atest_stop(&at);
		else
			ui_pop();
		ui_dirty();
		return true;
	}
	return false;	// BACK: the stack pops, and run_leave cancels
}

static void run_leave(void)
{
	m17l_atest_cancel(&at);	// a recording under way is discarded; a finished one stays
}

const ui_scr_def_t m17a_atest_run_screen = {
	.name = "m17a-atest-run", .flags = 0, .key = run_key, .draw = run_draw, .leave = run_leave,
};

// ------------------------------------------------------------------------------------------- statistics

#define S_ROWS 14u

static uint16_t st_count(void)
{
	return (uint16_t)S_ROWS;
}

static void st_item(uint16_t i, ui_item_t *it)
{
	m17l_atest_tlm_t m;
	sbuf_t b;

	if (i >= S_ROWS)
		return;
	m17l_atest_telemetry(&at, &m);
	sb_init(&b, it->value, sizeof it->value);
	switch (i) {
	case 0:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_MODE, "Recording"));
		sb_str(&b, kind_name(m.mode));
		break;
	case 1:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_LEN, "Length"));
		sb_secs(&b, m.rec_ms);
		sb_str(&b, " / ");
		sb_secs(&b, m.cap_ms);
		break;
	case 2:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_POOL, "Memory used"));
		sb_u32(&b, m.pool_used, 1);
		sb_str(&b, " / ");
		sb_u32(&b, m.pool_bytes, 1);
		break;
	case 3:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_CLAST, "Codec time, last"));
		sb_u32(&b, m.codec_last_us, 1);
		sb_str(&b, " us");
		break;
	case 4:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_CMAX, "Codec time, longest"));
		sb_u32(&b, m.codec_max_us, 1);
		sb_str(&b, " us");
		break;
	case 5:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_CAVG, "Codec time, average"));
		sb_u32(&b, m.codec_avg_us, 1);
		sb_str(&b, " us");
		break;
	case 6:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_SAT, "Clipped input samples"));
		sb_u32(&b, m.saturated, 1);
		break;
	case 7:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_OCLIP, "Clipped output samples"));
		sb_u32(&b, m.out_clipped, 1);
		break;
	case 8:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_UNDER, "Late audio blocks"));
		sb_u32(&b, m.underruns, 1);
		break;
	case 9:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_OVER, "Dropped audio blocks"));
		sb_u32(&b, m.overruns, 1);
		break;
	case 10:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_BLOCKS, "Audio blocks"));
		sb_u32(&b, m.blocks, 1);
		break;
	case 11:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_CYCLES, "Record and play cycles"));
		sb_u32(&b, m.cycles, 1);
		break;
	case 12:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_ERRORS, "Actions ended in error"));
		sb_u32(&b, m.errors, 1);
		break;
	default:
		str_copy(it->label, sizeof it->label, TR(M17AT_S_LAST, "Last error"));
		sb_str(&b, m.last_err ? m17l_atest_err_name(m.last_err) : "-");
		break;
	}
}

const ui_scr_def_t m17a_atest_stats_screen = {
	.name = "m17a-atest-stats", .flags = SF_LIST, .prefix = TRN(M17AT_TITLE_STATS, "Audio statistics"),
	.hint = TRN(HINT_BACK, "Back"), .count = st_count, .item = st_item,
};

// ---------------------------------------------------------------------------------------------- the tick

// Every UI tick (ui_menus.c, ui_m17link_tick): timeouts, refusals, preemption and the end of each action, then a
// redraw of the action's screen every 100 ms while it changes
#ifdef M17L_ATEST_SIM
void m17l_atest_sim_poll(uint32_t now_ms);	// tests/host/sim/m17l_atest_sim.c: the radio and audio tasks' part
#endif

void ui_m17a_atest_tick(void)
{
#ifdef M17L_ATEST_SIM
	m17l_atest_sim_poll(hal_millis());
#endif
	if (!at_entered)
		return;
	m17l_atest_tick(&at);
	if (ui_frame()->scr == SCR_M17A_ATEST_RUN) {
		uint32_t now = hal_millis();
		if (now - at_drawn_ms >= 100u) {
			at_drawn_ms = now;
			ui_dirty();
		}
	}
}

// The telemetry for the general diagnostics (Session 3): "atest.*" keys, never any audio
void ui_m17a_atest_kv(void (*kv)(void *ctx, const char *key, const char *value), void *ctx)
{
	m17l_atest_kv(&at, kv, ctx);
}
#endif
