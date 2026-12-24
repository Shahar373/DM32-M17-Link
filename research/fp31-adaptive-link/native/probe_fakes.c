// SPDX-License-Identifier: MIT
// HOST ONLY: what the firmware's HD voice module asks of the radio, for libprobe.so. None of it is used by the prober
#include <stdbool.h>
#include <stdint.h>
uint32_t hal_cycles(void) { return 0; }
uint32_t hal_millis(void) { return 0; }
bool m17VoiceStreaming(void) { return false; }
bool m17VoiceBenchEnter(void) { return false; }
void m17VoiceBenchLeave(void) {}
