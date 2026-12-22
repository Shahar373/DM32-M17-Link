// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2 persistent preferences (CONFIG_M17LINK_PREFS, docs/field-preview-2/CHANNEL_MANAGEMENT.md): the Gateway and the
// reporting configuration, "ask for receipts", the message route, the Hebrew keypad and the notification style are
// kept in one versioned record (m17l_settings.h). Never kept: location sharing, the transmit confirmation, battery
// sharing, sending receipts, Remote TX. They are Off after every start, as before.
#ifndef M17LINK_PREFS_H
#define M17LINK_PREFS_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "config.h"
#if CONFIG_M17LINK_PREFS
#include "m17l_apps.h"
#include "m17l_settings.h"

#define M17L_PREFS_QUIET_MS	3000u	// a change is written after this long without another one

// UI task. Loads once (retrying until storage is ready), then writes a changed record. may_write: false while
// transmitting. Returns true once when a write failed, for the operator to hear of it
bool m17l_prefs_poll(m17l_apps_t *a, uint32_t now_ms, bool may_write);
void m17l_prefs_reset(void);		// forget what was loaded (the simulator's power cycle)

// The record's storage (m17link_prefs_kv.c on the radio, the simulator's own in RAM)
int m17l_prefs_port_read(uint8_t *buf, size_t cap, bool *writable);	// length, 0 none, -1 not ready yet
bool m17l_prefs_port_write(const uint8_t *buf, size_t len);		// false: busy, ask again
bool m17l_prefs_port_failed(void);					// a queued write failed (once)

// The choices the Messages screens hold themselves (m17link_ui.c)
void m17a_prefs_get(m17l_set_t *s);
void m17a_prefs_put(const m17l_set_t *s);
void m17a_prefs_failed(void);		// tells the operator a write failed
#endif
#endif
