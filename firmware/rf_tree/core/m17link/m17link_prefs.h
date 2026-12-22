// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2.1 kept preferences (CONFIG_M17LINK_FP21, docs/field-preview-2.1/FIRMWARE.md), in one versioned record
// (m17l_settings.h). Kept: the Gateway and the reporting configuration, "ask for receipts", the message route, the
// Hebrew keypad, the notification style and the device role. Never kept: location sharing, the confirmation of a report
// destination, battery sharing, answering receipts, host TX, Remote TX. They are Off after every start.
#ifndef M17LINK_PREFS_H
#define M17LINK_PREFS_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "config.h"
#if CONFIG_M17LINK_FP21
#include "../../m17link_apps/m17l_apps.h"
#include "../../m17link_apps/m17l_settings.h"

#define M17L_PREFS_POLL_MS	500u
#define M17L_PREFS_QUIET_MS	3000u	// a change is written after this long without another one
#define M17L_PREFS_RETRY_MS	60000u	// after a failed write

// UI task, once each tick. Loads once (retrying until storage is ready), then writes a changed record. may_write:
// false while transmitting. A failed write is said once and tried again after M17L_PREFS_RETRY_MS
void m17l_prefs_poll(m17l_apps_t *a, uint32_t now_ms, bool may_write);
void m17l_prefs_reset(void);		// forget what was loaded (the simulator's power cycle)

// The record's storage (m17link_prefs_kv.c on the radio, the simulator's own in RAM). _read: its length, 0 none, or:
#define M17L_PREFS_LATER	(-1)	// not now (storage not ready, or another firmware's codeplug): ask again
#define M17L_PREFS_LOCKED	(-2)	// an area of a newer version, a damaged one, or too long: defaults, write nothing
int m17l_prefs_port_read(uint8_t *buf, size_t cap);
bool m17l_prefs_port_write(const uint8_t *buf, size_t len);		// false: busy, ask again
bool m17l_prefs_port_failed(void);					// a queued write failed (once)

// The choices the Messages screens hold themselves (m17link_ui.c)
void m17a_prefs_get(m17l_set_t *s);
void m17a_prefs_put(const m17l_set_t *s);
void m17a_prefs_failed(void);		// tells the operator a write failed
// The kept role, taken up at start (m17link_rf.c): unlike m17r_svc_set_role it needs no key press; a role arms nothing
void m17r_svc_restore_role(uint8_t role);
#endif
#endif
