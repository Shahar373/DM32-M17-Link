// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// The HD reception screens' firmware side (m17link_hd_ui.h). UI task
#include "config.h"

#if CONFIG_M17LINK_HD_DATA	// the whole file
#include <string.h>
#include "board.h"
#include "m17/m17Voice.h"
#include "m17hd/m17hd_data.h"
#include "m17hd/m17hd_raw.h"
#include "m17hd/m17hd_self.h"
#include "m17hd/m17hd_voice.h"
#include "m17link/m17link_hd_ui.h"
#include "radio/radio_m17.h"
#if CONFIG_M17LINK_HD_TX
#include "m17hd/m17hd_link.h"
#include "m17hd/m17hd_tx.h"
#include "m17link/m17link_rf.h"
#endif
#include "ui/ui_nav.h"
#include "../../m17link_apps/m17l_pool.h"
#include "../../m17link_apps/m17l_rf_apps.h"

_Static_assert((int)M17HS_STANDARD == (int)RADIO_M17_HD_OFF && (int)M17HS_VOICE == (int)RADIO_M17_HD_VOICE &&
	       (int)M17HS_DATA == (int)RADIO_M17_HD_DATA,
	       "the screens' modes are the radio's");

void m17hs_status(m17hs_status_t *out)
{
	const m17hd_data_stats_t *d = m17hd_data_stats();
	radio_m17_hd_t r;

	radio_m17_hd_get(&r);
	*out = (m17hs_status_t){
		.want = r.want, .running = r.running, .session = r.session, .no_memory = r.no_memory, .raw = m17hd_raw_stats()->on,
		.have = d->have, .of = d->want, .objects = d->delivered, .repeats = d->repeats, .damaged = d->damaged,
		.refused = d->refused, .withheld = d->withheld, .calls = m17hd_voice_stats()->calls,
	};
#if CONFIG_M17LINK_HD_TX
	m17hd_link_view_t l;
	const m17hd_tx_stats_t *t = m17hd_tx_stats();

	m17hd_link_view(&l);
	out->inhibit = m17link_tx_inhibited(ui_view()->ch.rx_only);
	out->link = l.state;
	out->link_of = l.frames;
	out->link_have = (uint8_t)(l.frames - l.missing);
	out->answers = l.answers;
	out->withheld = l.answers_lost;
	out->enc_us = t->encode.max;
	out->late = t->late + t->underruns;
#endif
}

#if CONFIG_M17LINK_HD_TX
void m17hs_set(uint8_t mode)
{
	radio_m17_hd_set(mode);
	if (mode == M17HS_VOICE)
		radio_m17_hd_ptt_set(true);	// HD LIVE is a way to talk; HD DATA leaves the PTT as it is
}

uint8_t m17hs_codec(void)
{
	return radio_m17_hd_ptt() ? M17HS_CODEC_IMBE : m17VoiceTx1600Setting() ? M17HS_CODEC_1600 : M17HS_CODEC_3200;
}

bool m17hs_codec_set(uint8_t codec)
{
	if (codec == M17HS_CODEC_IMBE) {
		radio_m17_hd_ptt_set(true);
		return radio_m17_hd_ptt();
	}
	radio_m17_hd_ptt_set(false);
	m17VoiceSetTx1600(codec == M17HS_CODEC_1600);
	return true;
}

uint8_t m17hs_send(uint8_t kind, bool ask, uint64_t *to) { return (uint8_t)m17l_rf_hd_report(kind, ask, to); }
void m17hs_send_cancel(void) { m17hd_link_cancel(); }
bool m17hs_receipts(void) { return m17l_rf_hd_receipts(); }
void m17hs_receipts_set(bool on) { m17l_rf_hd_receipts_set(on); }

void m17hs_apl(m17hs_apl_t *out)
{
	memset(out, 0, sizeof *out);
#if M17L_DATAONLY
	const m17l_apps_t *a = m17l_rf_apps();

	if (a == NULL)
		return;
	const m17l_apps_dataonly_t *d = &a->dataonly;

	*out = (m17hs_apl_t){ .packets = d->packets, .messages = d->delivered, .acks = d->acks_sent, .receipts_off = d->receipts_off,
			      .not_for_us = d->not_for_us, .have = d->rx.active ? d->rx.have : 0, .of = d->rx.active ? d->rx.count : 0 };
#endif
}
#else
void m17hs_set(uint8_t mode) { radio_m17_hd_set(mode); }
#endif

#if CONFIG_M17LINK_HD_SELF
static bool test_on;
static volatile bool step_queued;

static bool call_heard(void) { return m17VoiceStreaming() || m17hd_voice_streaming(); }

// Audio task: one step, then the UI task asks for the next, so calls and beeps get their turn between two
static void step_job(void)
{
	(void)m17hd_self_step();
	step_queued = false;
}

m17hs_start_t m17hs_self_start(void)
{
	if (test_on)
		return M17HS_OK;
	if (call_heard() || board.audio == NULL || board.audio->defer == NULL)
		return M17HS_BUSY;
	m17hd_self_mem_t *m = m17l_pool_claim(M17L_POOL_HD_TEST, sizeof *m);

	if (m == NULL)
		return M17HS_MEMORY;
	m17hd_self_start(m);
	test_on = true;
	return M17HS_OK;
}

static void self_service(void)
{
	if (!test_on || step_queued)
		return;
	if (!m17hd_self()->running) {
		test_on = false;
		m17l_pool_release(M17L_POOL_HD_TEST);
		ui_dirty();
		return;
	}
	if (call_heard())
		return;				// the call first: the test goes on after it
	step_queued = true;
	if (!board.audio->defer(step_job))
		step_queued = false;		// the audio task has a job already
	else if (m17hd_self()->percent % 10u == 0)
		ui_dirty();
}

void m17hs_self(m17hs_self_t *out)
{
	const m17hd_self_t *r = m17hd_self();

	*out = (m17hs_self_t){ .running = r->running, .done = r->done, .percent = r->percent, .pass = r->pass,
			       .us = { r->enc_us, r->dec_us, r->voice_us, r->data_us } };
}
#else
m17hs_start_t m17hs_self_start(void) { return M17HS_BUSY; }
void m17hs_self(m17hs_self_t *out) { memset(out, 0, sizeof *out); }
static void self_service(void) { }
#endif

// Out of line: the message is too large for the UI task's tick
static __attribute__((noinline)) void deliver(void)
{
	static m17hd_mail_t m;

	while (m17hd_data_take(&m)) {
		uint64_t src = 0;

		for (unsigned i = 0; i < 6; i++)
			src = src << 8 | m.src[i];
		m17l_rf_apps_rx_hd(src, m.obj, m.n);
		ui_dirty();
	}
}

void m17hs_service(void)
{
	deliver();
	self_service();
}
#endif
