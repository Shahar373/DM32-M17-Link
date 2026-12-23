// SPDX-License-Identifier: MIT
// DM32-M17-Link FP3: HD frames built in memory: bits in, 46 coded bytes out. This file calls nothing of the radio. Two users:
// the transmit source (m17hd_tx.c, CONFIG_M17LINK_HD_TX) hands the bytes to M17's transmit engine; the offline self-test
// (m17hd_self.c) turns them into soft values as a perfect receiver would see them.
#ifndef M17HD_FRAME_H
#define M17HD_FRAME_H

#include "config.h"
#if CONFIG_M17LINK_HD_SELF || CONFIG_M17LINK_HD_TX
#include "m17hd.h"

void m17hd_code_header(const uint8_t bits30[30], uint8_t coded[M17HD_PAY_BITS / 8]);	// 240 bits with their CRC
void m17hd_code_voice(const uint8_t *const imbe[2], uint16_t sig, uint8_t coded[M17HD_PAY_BITS / 8]);
// A voice call's header, and the late entry record its frames repeat
void m17hd_voice_header(uint8_t b[30], uint8_t rec[15], const uint8_t dst[6], const uint8_t src[6], uint16_t session);
uint16_t m17hd_voice_sig(const uint8_t rec[15], unsigned frame, bool last);	// frame: from 0

#if CONFIG_M17LINK_HD_SELF
void m17hd_frame_header(const uint8_t bits30[30], int8_t soft[M17HD_FRAME_SYMS]);
void m17hd_frame_voice(const uint8_t imbe[2][M17HD_IMBE_BYTES], uint16_t sig, int8_t soft[M17HD_FRAME_SYMS]);
// A frame that is coded already: 46 bytes as on air (hdm_encode, hdm_header_build)
void m17hd_frame_coded(uint16_t sync, const uint8_t coded[M17HD_PAY_BITS / 8], int8_t soft[M17HD_FRAME_SYMS]);
#endif
#endif
#endif
