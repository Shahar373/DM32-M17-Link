/* SPDX-License-Identifier: MIT */
/* FP3 review: the real m17link_tx_guard.c (the operator's permission for injected TX) with the input task faked. HOST only. */
#include "radio/m17link_tx_guard.h"
#include "input/input.h"
int fake_src = INPUT_SRC_KEYS; uint32_t fake_keys, fake_now;
input_source_t input_last_source(void) { return (input_source_t)fake_src; }
uint32_t input_injected_keys(void) { return fake_keys; }
uint32_t hal_millis(void) { return fake_now; }
void g_input(int host, uint32_t keys, uint32_t now) { fake_src = host ? INPUT_SRC_HOST : INPUT_SRC_KEYS; fake_keys = keys; m17link_input_seen(host != 0, now); }
