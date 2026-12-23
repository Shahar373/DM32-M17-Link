// SPDX-License-Identifier: MIT
// HOST ONLY: builds HD voice bursts as dibits for tests and simulations. Kept out of firmware/ on purpose: no firmware
// image can link it (tests/test_native.py checks that no firmware source or build file names it).
#ifndef HD_TX_H
#define HD_TX_H
#include "m17hd.h"
// Symbols are dibits (0 = +1, 1 = +3, 2 = -1, 3 = -3), one per byte
void hd_tx_header(const uint8_t dst[6], const uint8_t src[6], unsigned version, unsigned kind, unsigned codec, unsigned flags,
		  unsigned session, const uint8_t meta[12], uint8_t syms[M17HD_FRAME_SYMS]);
void hd_tx_record(const uint8_t dst[6], const uint8_t src[6], unsigned version, unsigned codec, uint8_t rec[15]);
void hd_tx_voice(const uint8_t imbe[2][M17HD_IMBE_BYTES], unsigned sig, uint8_t syms[M17HD_FRAME_SYMS]);
// Preamble, two headers, pairs voice frames, end words up to a 144-symbol slot. Returns the symbols written (max: the
// buffer's size), 0 when they do not fit
unsigned hd_tx_burst(const uint8_t dst[6], const uint8_t src[6], unsigned session, const uint8_t (*imbe)[M17HD_IMBE_BYTES],
		     unsigned pairs, uint8_t *syms, unsigned max);
#endif
