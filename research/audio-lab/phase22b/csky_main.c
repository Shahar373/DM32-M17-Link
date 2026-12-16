// SPDX-License-Identifier: MIT
// Phase 22B: a link root for the C-SKY size/stack build of the audio diagnostic candidate (never run, never flashed).
// Every entry point is reachable, so --gc-sections keeps exactly what an integration would link.
#include "m17l_adiag.h"

static uint8_t pool[M17L_ADIAG_POOL_FOR_MS(3000)];
static c2fx_scratch_t scratch;
static union { c2fx_enc_t e32; c2x1600_enc_t e16; } enc;
static union { c2fx_dec_t d32; c2x1600_dec_t d16; } dec;
static m17l_adiag_t diag;
volatile int sink;

int main(void)
{
    static int16_t blk[M17L_ADIAG_BLOCK];
    m17l_adiag_codec_t c = {&enc.e32, &dec.d32, &enc.e16, &dec.d16, &scratch};
    m17l_adiag_status_t st;
    sink = m17l_adiag_init(&diag, pool, sizeof pool, &c);
    sink += m17l_adiag_monitor_start(&diag);
    sink += m17l_adiag_record_start(&diag, 0, M17L_ADIAG_C1600);
    sink += m17l_adiag_mic_block(&diag, blk, blk);
    sink += m17l_adiag_record_stop(&diag);
    sink += m17l_adiag_process_step(&diag);
    sink += m17l_adiag_play_start(&diag, M17L_ADIAG_PLAY_3200);
    sink += m17l_adiag_play_block(&diag, blk);
    sink += (int)m17l_adiag_capacity_ms(sizeof pool, M17L_ADIAG_COMPARE);
    m17l_adiag_cancel(&diag);
    m17l_adiag_status(&diag, &st);
    m17l_adiag_exit(&diag);
    return sink + st.state;
}
