// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Debug link view section "m17_csma" (48, overlay 0309): the most recent M17 message request's channel access, read
// only (radio/m17link_csma_diag.h). Nothing here can key, change a threshold or touch a setting. One reply holds the
// whole section (under DL_REPLY_MAX); keys are short for that reason. docs/phase12/CSMA_DIAGNOSTICS.md lists them.
#include "config.h"

#if CONFIG_M17LINK_CSMA_DIAG
#include "debuglink/dl_fmt.h"
#include "hal_time.h"
#include "radio/radio.h"
#include "radio/m17link_csma_diag.h"
#include "m17link/m17link_rf.h"

static const char *result_name(uint8_t r)
{
	// radio_m17_msg_tx_reason_t (core/radio/radio_m17_msg_tx.h)
	static const char *const n[] = { "none", "sent", "busy", "context", "guard", "address", "fit", "refused",
					 "failed", "timeout" };
	return r < sizeof n / sizeof n[0] ? n[r] : "unknown";
}

void m17link_csma_view(dl_text_t *t)
{
	m17l_csma_diag_t d;
	bool ok = m17l_csma_diag_get(&d);
	uint32_t now = hal_millis();

	dl_text(t, "m17_csma.built=1\nm17_csma.consistent=%u\nm17_csma.seq=%lu\n", ok ? 1u : 0u, (unsigned long)d.seq);
	if (!ok)
		return;		// no consistent copy: say so rather than show a torn one
	// Serials as decimal text: the low 32 bits, the token the Messages hold (dl_fmt has no 64-bit form); serial_hi
	// stays 0 until 2^32 requests
	dl_text(t, "m17_csma.requests=%lu\nm17_csma.serial=%lu\nm17_csma.serial_hi=%lu\nm17_csma.kind=%s\n"
		"m17_csma.state=%s\n", (unsigned long)d.requests, (unsigned long)(uint32_t)d.serial,
		(unsigned long)(uint32_t)(d.serial >> 32), d.kind ? "stream" : "message", m17l_csma_diag_state_name(d.state));
	if (d.state == M17L_CSMA_NONE)
		return;
	uint32_t el = (d.state == M17L_CSMA_DONE ? d.end_ms : now) - d.start_ms;
	dl_text(t, "m17_csma.elapsed_ms=%lu\nm17_csma.age_ms=%lu\nm17_csma.samples=%lu\nm17_csma.clear=%lu\n"
		"m17_csma.busy=%lu\n", (unsigned long)el,
		(unsigned long)(d.state == M17L_CSMA_DONE ? now - d.end_ms : 0u), (unsigned long)d.samples,
		(unsigned long)d.clear, (unsigned long)d.busy);
	dl_text(t, "m17_csma.gap_max_ms=%lu\nm17_csma.gap_mean_ms=%lu\nm17_csma.gap_resets=%lu\n"
		"m17_csma.ready_resets=%lu\nm17_csma.grants=%lu\n", (unsigned long)d.gap_max_ms,
		(unsigned long)(d.samples > 1 ? d.gap_sum_ms / (d.samples - 1) : 0u), (unsigned long)d.gap_resets,
		(unsigned long)d.ready_resets, (unsigned long)d.grants);
	// Each condition counted on its own: one sample can count under several
	dl_text(t, "m17_csma.n_not_ready=%lu\nm17_csma.n_settle=%lu\nm17_csma.n_noise_bad=%lu\nm17_csma.n_noise_open=%lu\n",
		(unsigned long)d.n_not_ready, (unsigned long)d.n_settle, (unsigned long)d.n_noise_bad,
		(unsigned long)d.n_noise_open);
	dl_text(t, "m17_csma.n_carrier=%lu\nm17_csma.n_rssi_bad=%lu\nm17_csma.n_rssi_busy=%lu\nm17_csma.n_locked=%lu\n"
		"m17_csma.alone_rssi=%lu\nm17_csma.only_invalid=%lu\n", (unsigned long)d.n_carrier,
		(unsigned long)d.n_rssi_bad, (unsigned long)d.n_rssi_busy, (unsigned long)d.n_locked,
		(unsigned long)d.alone[6], (unsigned long)d.only_invalid);
	// RSSI and noise as the receiver reported them: uncalibrated, in its own units. Empty: no valid reading
	if (d.rssi_max != INT16_MIN)
		dl_text(t, "m17_csma.rssi_min=%d\nm17_csma.rssi_max=%d\n", d.rssi_min, d.rssi_max);
	else
		dl_text(t, "m17_csma.rssi_min=\nm17_csma.rssi_max=\n");
	dl_text(t, "m17_csma.rssi_last=%d\nm17_csma.rssi_line=%d\n", d.rssi_last, d.rssi_line);
	if (d.noise_min != UINT8_MAX || d.noise_max != 0)
		dl_text(t, "m17_csma.noise_min=%u\nm17_csma.noise_max=%u\n", d.noise_min, d.noise_max);
	else
		dl_text(t, "m17_csma.noise_min=\nm17_csma.noise_max=\n");
	dl_text(t, "m17_csma.noise_last=%u\nm17_csma.noise_line=%u\nm17_csma.first_busy=0x%02x\nm17_csma.last_flags=0x%03x\n",
		d.noise_last, d.noise_line, d.first_busy, d.last_flags);
	dl_text(t, "m17_csma.result=%s\nm17_csma.why=%s\n", d.state == M17L_CSMA_DONE ? result_name(d.result) : "",
		m17l_csma_diag_why_name(d.why));
	// The radio's own result slot: the record and the slot describe the same request only if the serials match
#if CONFIG_M17_PACKET
	radio_m17_msg_tx_result_t r;
	bool have = radio_get_m17_msg_tx_result(&r);
	dl_text(t, "m17_csma.slot_serial=%lu\nm17_csma.slot_matches=%u\n", have ? (unsigned long)(uint32_t)r.serial : 0ul,
		have && d.state == M17L_CSMA_DONE && r.serial == d.serial && r.reason == d.result ? 1u : 0u);
#endif
}
#endif
