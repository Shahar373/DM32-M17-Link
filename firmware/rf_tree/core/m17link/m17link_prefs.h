// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// FP2.1 (overlay 1810): M17Link's preferences kept across restarts. Loaded once, then written when the operator changes
// one and it has stayed so for a few seconds. Kept: ask-for-receipts, where messages go, the keypad layout, final
// letters, notices, the Gateway's callsign, the report format and intervals, device telemetry, the low-battery policy
// and the device role. Never kept: location sharing (Off after every restart), the confirmation of a report
// destination, Host TX, Remote TX, answering receipts, sharing position or battery
#ifndef M17LINK_PREFS_H
#define M17LINK_PREFS_H

#include <stdbool.h>
#include <stdint.h>
#include "../../m17link_apps/m17l_apps.h"

// Once each UI tick, after the M17Link services
void m17x_prefs_tick(m17l_apps_t *a, uint32_t now_ms);
// Forget what was loaded, as a restart does (the simulator)
void m17x_prefs_restart(void);

// The message editor's and notices' preferences (core/m17link/m17link_ui.c)
void m17a_ui_prefs_get(uint8_t *layout, bool *auto_final, bool *quiet);
void m17a_ui_prefs_set(uint8_t layout, bool auto_final, bool quiet);
// The stored role, taken up at start: unlike m17r_svc_set_role it needs no key press, and a role arms nothing
void m17r_svc_restore_role(uint8_t role);

#endif
