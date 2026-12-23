// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3 laboratory: HD frames built in memory, for the offline self-test (m17hd_self.c) and for nothing else.
// The output is an array of soft values as a perfect receiver would see them, not symbols for a modulator, and this file
// calls nothing of the radio: no profile with it has a transmit path (docs/fp3/HD_LAB.md, the build checks both).
#ifndef M17HD_FRAME_H
#define M17HD_FRAME_H

#include "config.h"
#if CONFIG_M17LINK_HD_SELF
#include "m17hd.h"

void m17hd_frame_header(const uint8_t bits30[30], int8_t soft[M17HD_FRAME_SYMS]);	// 240 bits with their CRC
void m17hd_frame_voice(const uint8_t imbe[2][M17HD_IMBE_BYTES], uint16_t sig, int8_t soft[M17HD_FRAME_SYMS]);
// A frame that is coded already: 46 bytes as on air (hdm_encode, hdm_header_build)
void m17hd_frame_coded(uint16_t sync, const uint8_t coded[M17HD_PAY_BITS / 8], int8_t soft[M17HD_FRAME_SYMS]);
#endif
#endif
