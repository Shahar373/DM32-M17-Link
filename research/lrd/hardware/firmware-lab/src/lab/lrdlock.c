// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: the transmitter's and the data flash's lock (lrdlock.h)
#include "config.h"
#if CONFIG_M17LINK_LRD_LAB
#include "lab/lrdlock.h"

#if !CONFIG_M17LINK_RX_ONLY || !CONFIG_M17LINK_NO_TX_PATH
#error "the LRD laboratory image is receive only"
#endif

lrdlock_counts_t lrdlock;

// From RAM: the callers may be interrupts while the program flash is busy
#if defined(__csky__)
#define LRD_RAM		__attribute__((section(".ramfunc"), noinline))
#else
#define LRD_RAM
#endif

LRD_RAM bool lrdlock_pin(uint8_t pin, bool level)
{
	if (level && (pin == LRDLOCK_PIN_UHF_PA || pin == LRDLOCK_PIN_VHF_PA)) {
		lrdlock.pa = lrdlock.pa + 1u;
		return false;
	}
	return true;
}

// 0x30 is the chip's block enables. Idle 0x0000 and the step 0x0200 (set-up B), receive 0xBFF1. Set-up tables write
// nothing else there but the transmit words 0xC1FE; whatever else is asked is refused, not understood
LRD_RAM bool lrdlock_rf(uint8_t reg, uint16_t val)
{
	if (reg == LRDLOCK_RF_STATE_REG && val != 0x0000u && val != 0x0200u && val != 0xBFF1u) {
		lrdlock.rf = lrdlock.rf + 1u;
		return false;
	}
	return true;
}
#endif
