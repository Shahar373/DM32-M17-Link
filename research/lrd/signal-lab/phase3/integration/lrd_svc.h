// SPDX-License-Identifier: MIT
// LRD inside the firmware, the smallest set of doors. RESEARCH CODE: a build trial, never flashed. See lrd_svc.c
#ifndef LRD_SVC_H
#define LRD_SVC_H
#include <stdbool.h>
#include <stdint.h>

typedef struct { uint32_t pair; uint8_t msg, kind, fmt, result; uint8_t bits[56]; } lrd_note_t;       // what the display or the host gets: a message, or how mine ended

// dmr task, inside the modem's lock
void lrd_svc_samples(const int16_t *x, unsigned n, bool gap, uint32_t t_us);
int lrd_svc_tx(uint8_t *dibits, unsigned n);            // n symbols of 4800/s, four a byte, for the transmitter's next chunk. -> how many of them there are; fewer than n: it is over
// radio task
bool lrd_svc_on(bool on);                               // takes or gives back the memory
void lrd_svc_peers(const uint32_t *pair, unsigned n);
void lrd_svc_poll(uint32_t now_ms);
bool lrd_svc_send(uint32_t now_ms, uint32_t pair, uint8_t msg, const uint8_t *bits, unsigned nbits, uint32_t deadline_ms, bool normal_first);
bool lrd_svc_heard_normally(uint32_t pair, uint8_t msg);
void lrd_svc_normal_over(uint32_t now_ms, bool confirmed, bool on_air);
void lrd_svc_cancel(uint32_t now_ms);                   // the operator's key, emergency, transmit lock, power off
bool lrd_svc_take(lrd_note_t *out);
unsigned lrd_svc_busy(void);                            // 0 nothing, 1 wants the normal try, 2 wants the transmitter, 3 waits for an answer
#endif
