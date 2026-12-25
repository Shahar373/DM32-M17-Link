// SPDX-License-Identifier: MIT
// SIMULATION: the DM-32's own PTT gate (drivers/input/sharedptt, unchanged) on a made-up line. Time runs in steps of 1 ms, the key is scanned
// every 10 ms and debounced over two scans as boards/dm32/input_dm32.c does. A held key grounds the line: from then on no byte arrives.
//
// ptt_line CASE: prints "delay taken lost worst best" over all phases of the press against scan and traffic
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "input/sharedptt/shared_ptt.h"

#define NEVER -1
enum { SCAN = 10, HOLD = 3000 };

// Computer: a request of req ms every `every` ms; the radio's answer of ans ms starts wait ms after it. 0: a silent cable.
// tx_end: the radio transmits until this long after the press (0: it does not). say: it writes its final state this long after the end of its
// transmission (NEVER: nothing). again: the key is released this long after the end and pressed again 200 ms later (NEVER: held)
typedef struct { int every, req, wait, ans, tx_end, say, again; } line_t;

// ms from the press to the scan that reports it, counted from `from`; NEVER
static int run(const line_t *l, int phase, int scan_phase, bool *stuck)
{
	shared_ptt_t s = { 0 };
	shared_ptt_line_t u = { 0 };
	int t0 = 20000 + phase, end = t0 + l->tx_end, last = 0, got = NEVER;
	int up = l->again == NEVER ? 1 << 30 : end + l->again, down = l->again == NEVER ? 1 << 30 : up + 200;

	*stuck = false;
	for (int t = 0; t < t0 + l->tx_end + HOLD; t++) {
		bool key = (t >= t0 && t < up) || t >= down, low = key;
		int k = l->every ? t % l->every : 1 << 20;

		u.keyed = l->tx_end != 0 && t > 1000 && t < end;
		if (!key && k < l->req) {		// the computer writes: good bytes, and 0 bits that pull the line low
			u.rx_seen = true;
			u.rx_ms = (uint32_t)t;
			low = (t * 7 + k) % 3 != 0;
		}
		bool answered = l->every && t - k + l->req <= t0;	// the request came whole before the key grounded the line
		if ((answered && k >= l->req + l->wait && k < l->req + l->wait + l->ans) || (l->say != NEVER && t >= end + l->say && t < end + l->say + 2)) {
			u.tx_seen = true;
			u.tx_ms = (uint32_t)t;
		}
		if (t == t0)
			u.flagged++;			// the break
		if (t % SCAN != scan_phase)
			continue;
		int now = shared_ptt_pressed(&s, low, &u, (uint32_t)t);
		if (now && last && t >= t0 && got == NEVER)
			got = t - (t >= down ? down : t0);
		if (now && last && t < t0) {
			puts("a press from nothing");
			exit(1);
		}
		last = now;
		*stuck = *stuck || shared_ptt_stuck(&s, (uint32_t)t);
	}
	return got;
}

int main(int c, char **v)
{
	if (c != 8)
		return 2;
	line_t l = { atoi(v[1]), atoi(v[2]), atoi(v[3]), atoi(v[4]), atoi(v[5]), atoi(v[6]), atoi(v[7]) };
	int n = l.every ? l.every : SCAN, taken = 0, lost = 0, best = 1 << 30, worst = -1, stuck = 0;

	for (int p = 0; p < n; p++)
		for (int sp = 0; sp < SCAN; sp++) {
			bool st;
			int d = run(&l, p, sp, &st);

			stuck += st;
			if (d == NEVER) {
				lost++;
			} else {
				taken++;
				best = d < best ? d : best;
				worst = d > worst ? d : worst;
			}
		}
	printf("{\"taken\": %d, \"lost\": %d, \"stuck\": %d, \"best_ms\": %d, \"worst_ms\": %d}\n", taken, lost, stuck, taken ? best : -1, worst);
	return 0;
}
