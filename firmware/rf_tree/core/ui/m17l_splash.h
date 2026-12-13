// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link start-up screen (Session 3, overlay 0203, CONFIG_M17LINK_SPLASH)
#ifndef M17L_SPLASH_H
#define M17L_SPLASH_H

// Draws the M17LINK start-up screen in place of RadioFoundry's: the logo (core/ui/m17l_logo_data.inc, made by
// tools/radio_ui/boot_logo.py), the name, the owner's two boot lines from the codeplug (or the radio's name and
// "Digital Voice & Data" when both are empty) and, along the bottom, "RadioFoundry" with the version. Only the
// application's screen changes: the bootloader and the recovery screens are not touched
void m17l_splash_draw(const char *board_name, const char *version, const char *line1, const char *line2);

#endif
