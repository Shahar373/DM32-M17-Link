// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Host test of the home's "Last heard" choice (firmware/rf_tree/core/ui/m17l_e3_heard.h, Phase 25B, KI-25.1-1).
// Synthetic candidates only: no radio, no display.
#include <stdio.h>
#include "m17l_e3_heard.h"

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

int main(void)
{
	// age: plain, zero, a stamp a little ahead of now, and across the 32-bit wrap
	CHECK(e3h_age(1000, 400) == 600);
	CHECK(e3h_age(1000, 1000) == 0);
	CHECK(e3h_age(1000, 1005) == 0);
	CHECK(e3h_age(5, 0xFFFFFFF0u) == 21);

	// freshness: the average is shown below ten minutes only
	CHECK(e3h_fresh(0));
	CHECK(e3h_fresh(E3H_FRESH_MS - 1));
	CHECK(!e3h_fresh(E3H_FRESH_MS));
	CHECK(!e3h_fresh(0xFFFFFFFFu));

	// nothing: no candidate at all, or only empty ones -> "Nobody yet", never an invented station
	CHECK(e3h_newest(NULL, 0, 0) == -1);
	e3h_cand_t none[3] = { { 0, 100, E3H_STREAM }, { 0x1234, 100, E3H_NONE }, { 0, 0, E3H_NONE } };
	CHECK(e3h_newest(none, 3, 1000) == -1);

	// KI-25.1-1: a text heard after a report wins (before 25B only the report table was read)
	e3h_cand_t c[3] = {
		{ 0, 0, E3H_NONE },			// link quality: nothing
		{ 0xAAAA, 9000, E3H_TEXT },		// a text 1 s ago
		{ 0xBBBB, 2000, E3H_REPORT },		// a report 8 s ago
	};
	CHECK(e3h_newest(c, 3, 10000) == 1);
	// the report is newer: it wins
	c[2].at_ms = 9500;
	CHECK(e3h_newest(c, 3, 10000) == 2);
	// a stream as new as the report wins the tie (listed first: the most specific source)
	c[0] = (e3h_cand_t){ 0xCCCC, 9500, E3H_STREAM };
	CHECK(e3h_newest(c, 3, 10000) == 0);
	// a packet heard later than everything
	c[0] = (e3h_cand_t){ 0xDDDD, 9900, E3H_PACKET };
	CHECK(e3h_newest(c, 3, 10000) == 0);
	// a stamp ahead of now counts as age 0 and does not lose to an older one
	c[1].at_ms = 10050;
	CHECK(e3h_newest(c, 3, 10000) == 1);

	// the clock wrapped between two candidates: the one after the wrap is newer
	e3h_cand_t w[2] = { { 1, 0xFFFFFF00u, E3H_REPORT }, { 2, 0x10, E3H_TEXT } };
	CHECK(e3h_newest(w, 2, 0x20) == 1);

	printf("e3_heard: %d checks, %d failed\n", checks, fails);
	return fails != 0;
}
