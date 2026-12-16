// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link home screen layouts (CONFIG_M17LINK_HOME 1 A minimal, 2 B technical, 3 C balanced, 4 D
// communication first, 5 E, 6 E.3 technical in core/ui/m17l_home_e3.c; 0 RadioFoundry's)
#ifndef M17L_HOME_H
#define M17L_HOME_H

#include <stdbool.h>
#include "radio/radio.h"
#include "ui_screens.h"

// Draws the idle home screen below the status strip: true when it did, false to leave the screen to RadioFoundry
// (any state but a quiet idle channel)
bool m17l_home_draw(const radio_view_t *v, const ui_state_t *s);

#endif
