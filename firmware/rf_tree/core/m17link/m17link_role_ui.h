// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Device role and Gateway status screens (overlay 1680, CONFIG_M17LINK_ROLE; docs/post-rc1/DEVICE_ROLES.md). The
// screens read and set through these service functions: the firmware binding is core/m17link/m17link_rf.c, the
// simulator's is sim/m17l_role_sim.c. Experimental: nothing here transmits, arms or stores anything.
#ifndef M17LINK_ROLE_UI_H
#define M17LINK_ROLE_UI_H

#include "config.h"

#ifndef CONFIG_M17LINK_ROLE
#define CONFIG_M17LINK_ROLE 0
#endif

#if CONFIG_M17LINK_ROLE
#include <stdbool.h>
#include <stdint.h>
#include "m17link/m17link_role.h"

// A snapshot for the Gateway status screen; false: no host port in this build (every row then reads UNKNOWN)
bool m17r_svc_status(m17l_gwstat_t *out);
// The operator selected a role with the radio's own keys. False: refused (not a role, or not the radio's own key)
bool m17r_svc_set_role(uint8_t role);

void m17r_open_role(void);	// Device role: the three roles, then Gateway status
void m17r_open_status(void);	// Gateway status
#if CONFIG_M17LINK_NAV4
#include "ui/ui_screens.h"
void m17r_role_value(ui_item_t *it);	// a row's value: the role in force
#endif

#define M17R_MENU_ROW 1
#else
#define M17R_MENU_ROW 0
#endif

#endif
