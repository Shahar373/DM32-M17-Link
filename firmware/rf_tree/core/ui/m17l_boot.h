// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// M17Link Preview start-up screen (Phase 25B, overlay 1200, CONFIG_M17LINK_BOOT 1..3; docs/phase25b/BOOT_SCREEN.md)
#ifndef M17L_BOOT_H
#define M17L_BOOT_H

// Draws the Preview start-up screen in place of the M17LINK one (m17l_splash_draw calls it when CONFIG_M17LINK_BOOT is
// set): the radio's model and the base firmware's version are the only data shown. The bootloader, the recovery
// screens and the time the screen stays are not touched
void m17l_boot_draw(const char *board_name, const char *version);

#endif
