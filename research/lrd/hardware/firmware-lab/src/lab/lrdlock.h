// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: one lock for the transmitter and one for the data flash, at the lowest function each
// write goes through. What starts and feeds a transmission is not linked in this image (the build checks it; two dead
// ends of the DMR engine's interrupt still are, RX_ONLY_AUDIT.md); this is what still holds if something new calls one
// of these functions. Code that writes any register by address is not linked either, a lock could not see it. Every refusal is counted and the host can read the counts.
//
//   the power amplifier's two select pins	hrc_pin_write, hrc_pin_out (platform/hrc7000/gpio.c)
//   the RF chip's transmit state		rfbus_write (drivers/rf/rfbus/rfbus.h)
//   a DMR burst's key-up, the PA drive	burst_on, fm_key_down (boards/dm32/radio_dm32.c): empty
//   the data flash (codeplug, settings)	write and erase (platform/hrc7000/flash_spi0.c)
#ifndef LRDLOCK_H
#define LRDLOCK_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
	volatile uint32_t pa;		// a PA select asked high
	volatile uint32_t rf;		// an RF chip state other than idle or receive
	volatile uint32_t flash;	// a data flash write or erase
} lrdlock_counts_t;

extern lrdlock_counts_t lrdlock;

// May this pin be driven to this level? The DM-32UV's PA selects (boards/dm32/pins.h, checked there) never high
bool lrdlock_pin(uint8_t pin, bool level);
// May this word go to the FD6818? Its state register takes the words of idle and receive only (fd6818.c, fd6818_setup_b.c)
bool lrdlock_rf(uint8_t reg, uint16_t val);
// Never: nothing the radio keeps is changed. Inline, so that the compiler drops the program and erase code behind it
static inline bool lrdlock_flash(void)
{
	lrdlock.flash = lrdlock.flash + 1u;
	return false;
}

#define LRDLOCK_PIN_UHF_PA	0x23u
#define LRDLOCK_PIN_VHF_PA	0x37u
#define LRDLOCK_RF_STATE_REG	0x30u

#endif
