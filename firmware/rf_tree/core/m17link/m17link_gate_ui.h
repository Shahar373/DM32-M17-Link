// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// The page that lets a computer on the cable write the codeplug, and its signs elsewhere (cps/cps_gate.h). PROTOTYPE, no production profile
#ifndef M17LINK_GATE_UI_H
#define M17LINK_GATE_UI_H

#include "cps/cps_gate.h"

#if CONFIG_M17LINK_CPS_GATE
#include "ui/ui_screens.h"
#include "ui/ui_nav.h"
#include "ui/fmt.h"

extern const ui_scr_def_t m17w_gate_screen;
void m17w_open(void);			// Settings > Computer writing
void m17w_value(ui_item_t *it);		// that row's value
bool m17w_active(void);			// open, or a write is being finished: Home shows it
void m17w_tick(void);			// every UI tick: the clock on the screen, and the notices
#endif

#endif
