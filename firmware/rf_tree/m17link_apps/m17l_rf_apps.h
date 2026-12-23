// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link applications inside RadioFoundry (CONFIG_M17LINK_APPS): the messenger, the link tester and the
// voice+data queue of DM32-M17-Link's firmware/apps, bound to the radio (m17l_rf_glue.c) or, in uiSim, to fakes.
//   M17 receiver (m17Voice.c, m17_air.c) --m17l_rf_apps_rx_*--> bounded rings --m17l_rf_apps_poll (UI task)--> apps
//   UI task --> radio_req_m17_msg_send / radio_req_m17_packet_send: the radio core's own message slot and TX checks
//   audio callback --> m17l_apps_tx_data --> the data half of the radio's own 1600 voice frames
// Messages live in RAM: no flash region is approved for them yet (docs/architecture/MESSENGER.md, storage)
#ifndef M17L_RF_APPS_H
#define M17L_RF_APPS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "config.h"

#if CONFIG_M17LINK_APPS
#include "m17l_apps.h"
#include "m17l_lq.h"

// The UI task's instance (NULL before the first poll)
m17l_apps_t *m17l_rf_apps(void);
// UI task, every tick
void m17l_rf_apps_poll(void);
#if CONFIG_M17LINK_HD_DATA
// UI task: a received HD DATA object, checked, for this station (m17l_apps_rx_hd)
bool m17l_rf_apps_rx_hd(uint64_t src, const uint8_t *obj, uint16_t n);
#endif
// Quick reply sync for the TNC (host task; m17_tnc_hal_t quick_get / quick_set, m17l_qsync.h). Volatile: a SET lasts
// until power-off. quick_set returns 0xFE (M17_TNC_QR_BUSY) while an earlier SET waits for the UI task
size_t m17l_rf_quick_get(const uint8_t **out);
uint8_t m17l_rf_quick_set(const uint8_t *rec, size_t len, uint8_t *seq);
// M17 receiver task: a packet that passed its CRC (lsf: the frame's LSF; td: type byte, then data; len: both)
void m17l_rf_apps_rx_packet(const uint8_t lsf[30], const uint8_t *td, uint16_t len);
// Radio health (key=value, "-" when unavailable): battery, firmware, uptime, mode, RSSI, codec time, deadline misses,
// voice queue under/overruns, stacks, heap, watchdog gap, TX timeout and permission. For the debug link, HTTP and the
// Health screen
void m17l_rf_health(m17l_kv_fn kv, void *ctx);
// Band scope (CONFIG_M17LINK_SCOPE): why it cannot run now (0 it can, 1 transmitting, 2 receiving a signal, 3 not in
// the VFO, 4 scan or dual watch, 5 hotspot, 6 not built, 7 switched off), and the VFO tuned to a frequency the
// operator picked on it. The scope is off at power-on (experimental) unless built with CONFIG_M17LINK_SCOPE_ON=1;
// only the operator's key on the scope screen switches it on, until power-off
uint8_t m17l_rf_scope_why(void);
bool m17l_rf_scope_enabled(void);
void m17l_rf_scope_enable(bool on);
void m17l_rf_scope_tune(uint32_t hz);

// Link quality (m17l_lq.h, docs/architecture/LINK_QUALITY_BACKEND.md): the M17 receiver's taps write it (its task
// only), whatever the host link does. RSSI is the radio view's, sampled with each frame
void m17l_rf_lq_lsf(const uint8_t lsf[30]);
void m17l_rf_lq_frame(uint16_t fn_raw, int errs, bool lich_bad);
void m17l_rf_lq_packet(const uint8_t lsf[30]);
void m17l_rf_lq_end(void);
// For the UI and the debug link (any task): the collector, read only through m17l_lq_current / _heard / _station,
// which copy consistently. NULL until the receiver heard anything since power-on
const m17l_lq_t *m17l_rf_lq(void);
#endif
#if CONFIG_M17LINK_HD_TX
// One position (kind 2) or telemetry (kind 3) report by HD DATA, at the operator's request. ask: only where it would go
typedef enum { M17L_HD_REPORT_OK, M17L_HD_REPORT_NO_STATION, M17L_HD_REPORT_NO_DATA, M17L_HD_REPORT_MODE, M17L_HD_REPORT_INHIBIT,
	       M17L_HD_REPORT_BUSY } m17l_hd_report_t;
m17l_hd_report_t m17l_rf_hd_report(uint8_t kind, bool ask, uint64_t *to);
bool m17l_rf_hd_receipts(void);			// this radio answers HD DATA that asks for it
void m17l_rf_hd_receipts_set(bool on);
void m17l_rf_msg_stop(uint32_t local, uint8_t why);	// m17l_msgr_stop, and the radio's request with it
#endif
#endif
