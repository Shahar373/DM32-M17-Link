// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// The Device info screen (overlay 1400): the interface for the menu's owner. This overlay adds the screen and its
// SCR_M17L_DEVDIAG number but no menu row, so the shared menus stay as they are. A menu places it with:
//
//   #include "m17link/m17link_devdiag_ui.h"
//   #if M17L_DEVDIAG_MENU_ROW
//   case MY_ROW_DEVICE_INFO: m17l_devdiag_open(); return;   // label: TR(M17D_TITLE, "Device info")
//   #endif
//
// M17L_DEVDIAG_MENU_ROW is 1 when the build has the screen (CONFIG_M17LINK_DEVDIAG >= 1), else 0. In the host
// simulator, the script word "devdiag" opens it (tests/host/sim/ui_sim.c).
#ifndef M17LINK_DEVDIAG_UI_H
#define M17LINK_DEVDIAG_UI_H

#include "config.h"

#if CONFIG_M17LINK_DEVDIAG
#define M17L_DEVDIAG_MENU_ROW	1
// Open the screen (UI task)
void m17l_devdiag_open(void);
#else
#define M17L_DEVDIAG_MENU_ROW	0
#endif

#endif
