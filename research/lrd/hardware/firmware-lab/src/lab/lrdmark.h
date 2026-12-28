// SPDX-License-Identifier: MIT
// DM32-M17-Link LRD laboratory: the image says what it is, to the computer (VERSION, lab=) and on every screen, so that
// nobody takes the radio for a normal one
#ifndef LRDMARK_H
#define LRDMARK_H

#define LRDMARK_NAME	"lrd-rx-only"
#define LRDMARK_TEXT	"LRD LAB - RX ONLY"
#define LRDMARK_ROWS	18
// RGB565. The panel shows 16 colors at a time; these two are always among them (gfx.c)
#define LRDMARK_RED	0xC800u
#define LRDMARK_WHITE	0xFFFFu

// The UI task, last thing before a frame is sent: a red strip over the bottom rows of whatever is shown
void lrdmark_draw(void);

#endif
