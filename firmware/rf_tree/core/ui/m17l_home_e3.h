// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Home design E.3 "Technical" (Phase 25A, CONFIG_M17LINK_HOME=6, docs/phase25a/HOME_E3_ARCHITECTURE.md)
#ifndef M17L_HOME_E3_H
#define M17L_HOME_E3_H

#include <stdbool.h>
#include "radio/radio.h"
#include "ui_screens.h"

// The channel area of an M17 call being received, above RadioFoundry's own call lines, which start at top (they are
// drawn afterwards by ui_draw_home). True when it drew; false leaves the area to RadioFoundry (a small display)
bool m17l_home_e3_rx(const radio_view_t *v, const ui_state_t *s, int top);
#if CONFIG_M17LINK_RC21
// RC2.1: true when the home's RX block shows the caller and destination (RadioFoundry's receive lines then omit them)
bool m17l_home_e3_rx_caller(const ui_state_t *s);
#endif

#endif
