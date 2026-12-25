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

#if CONFIG_M17LINK_ROLE_AUTO
// The automatic role (overlay 3300, docs/fp31/s3/ROLE.md). m17r_svc_set_role then takes a policy, M17L_POLICY_*, and
// m17r_svc_status's role is the one in force
#include "m17link/m17link_autorole.h"
typedef struct {
	uint8_t policy, why;	// M17L_POLICY_*, M17L_ROLEWHY_*
} m17r_auto_t;
void m17r_svc_auto(m17r_auto_t *out);
void m17link_local_ptt(bool down);	// input task, INPUT_LOCAL_PTT (input/input_forward.h): the radio's own PTT key

// The settings record holds a role (0 Handheld, 1 Gateway, 2 PC), as FP3 reads it. Only a choice made by hand is kept: a Gateway that
// came by itself is Automatic, and Automatic is what 0 means at the next start. So Standalone lasts until the radio is turned off
static inline uint8_t m17r_kept_role(uint8_t policy)
{
	return policy == M17L_POLICY_GATEWAY ? M17L_DEVROLE_GATEWAY : policy == M17L_POLICY_TERMINAL ? M17L_DEVROLE_PC : M17L_DEVROLE_HANDHELD;
}
static inline uint8_t m17r_kept_policy(uint8_t role)
{
	return role == M17L_DEVROLE_GATEWAY ? M17L_POLICY_GATEWAY : role == M17L_DEVROLE_PC ? M17L_POLICY_TERMINAL : M17L_POLICY_AUTO;
}
#endif

void m17r_open_role(void);	// Device role: the choices, then Gateway status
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
