// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// RC2.1 handheld experience (overlay 1690, CONFIG_M17LINK_RC21): the main menu by task and its read-only screens
#ifndef M17LINK_RC21_H
#define M17LINK_RC21_H
#include <stdbool.h>
#include <stdint.h>
#include "config.h"
#if CONFIG_M17LINK_RC21
#include "ui/ui_screens.h"
uint16_t m17x_hub_count(void);
void m17x_hub_item(uint16_t i, ui_item_t *it);
bool m17x_hub_select(uint16_t i);	// false: the caller opens the row (Location)
extern const ui_scr_def_t m17x_diag_screen, m17x_counters_screen;
#if CONFIG_M17LINK_NAV4
extern const ui_scr_def_t m17n_comm_screen, m17n_sys_screen;	// FP3.1: the four-row menu's Communication and Settings
#include "m17link/m17link_gate_ui.h"	// m17w_gate_screen
#else
extern const ui_scr_def_t m17x_radio_screen;
#endif
#endif
#endif
