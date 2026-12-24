<!-- SPDX-License-Identifier: MIT -->
# Baseline: m17link-fp3-full at 5ea1b0d

Evidence: BUILD, static. Made by `tools/fwmatrix/resource_report.py`; nothing was measured on a radio.

Image SHA-256 `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`.

| | Used | 85 % line | Left |
|---|---|---|---|
| flash | 764,152 | 765,952 | 1,800 |
| ram | 177,280 | 179,737 | 2,457 |
| modem SRAM | 11,200 | (region 12,128) | 928 |

## Sections

| Section | Bytes |
|---|---|
| `.text` | 566,148 |
| `.rodata` | 187,140 |
| `.ramfunc` | 10,292 |
| `.data` | 572 |
| `.vectors` | 512 |
| `.ram_lo` | 9,596 |
| `.bss` | 122,604 |
| `.rtos_heap` | 33,696 |
| `.modem_bss` | 11,200 |

## Tasks

| Task | Stack | Deepest | Free | Entry |
|---|---|---|---|---|
| start | 2,560 | 1,692 | 672 | `startup_task, core/app/app.c:188` |
| host | 3,008 | 1,560 | 1,252 | `hostlink_task, core/hostlink/hostlink.c:840` |
| input | 1,024 | 432 | 396 | `input_task, core/input/input_task.c:186` |
| radio | 3,104 | 2,196 | 712 | `radio_task, core/radio/radio_task.c:511` |
| ui | 2,288 | 1,456 | 636 | `ui_task, core/ui/ui.c:267` |
| audio | 6,144 | 4,328 | 1,620 | `audio_task, platform/hrc7000/audio_pcm.c:436` |
| dmr | 2,048 | 1,156 | 696 | `dmr_task, platform/hrc7000/dmr_glue.c:322` |
| dmrrf | 1,344 | 712 | 436 | `rf_task_fn, platform/hrc7000/dmr_rfburst.c:238` |
| gps | 1,536 | 352 | 988 | `gps_task, platform/hrc7000/gps_hrc.c:116` |
| prvTimerTask | 1,024 | 296 | 532 | `prvTimerTask, third_party/FreeRTOS-Kernel/timers.c:310` |
| prvIdleTask | 576 | 260 | 120 | `prvIdleTask, table` |
| start-up | 2,048 | 308 | 1,544 | `main, before the scheduler` |
| irq | 2,048 | 424 | 1,496 | `vPortTickHandler, platform/hrc7000/time.c:114; 16 handlers, one at a time` |

## Flash by module (512 B and more)

| Module | Bytes |
|---|---|
| core/ui | 260,242 |
| core/m17link | 73,264 |
| core/radio | 58,487 |
| m17link_apps | 53,055 |
| (merged string literals) | 42,682 |
| core/dmr | 35,231 |
| core/debuglink | 25,534 |
| third_party/c2fx | 25,303 |
| core/m17hd | 20,802 |
| platform/hrc7000 | 19,500 |
| core/m17 | 18,772 |
| core/codeplug | 17,389 |
| core/mbe | 17,159 |
| drivers/modem | 12,633 |
| core/air | 10,686 |
| boards/dm32 | 8,801 |
| third_party/FreeRTOS-Kernel | 8,426 |
| core/cps | 7,247 |
| m17link_codec | 6,786 |
| core/input | 4,347 |
| core/storage | 4,245 |
| core/position | 3,992 |
| libgcc | 3,950 |
| drivers/rf | 3,640 |
| core/crash | 2,448 |
| core/hostlink | 2,384 |
| core/settings | 2,244 |
| core/support | 2,113 |
| drivers/cal | 1,838 |
| libc | 1,784 |
| drivers/bcast | 1,530 |
| core/app | 1,280 |
| core/fec | 1,224 |
| drivers/input | 806 |
| drivers/gps | 694 |
| drivers/flash | 677 |
| drivers/display | 658 |
| drivers/bus | 528 |

## RAM by module (512 B and more)

| Module | Bytes |
|---|---|
| platform/hrc7000 | 52,715 |
| core/ui | 50,376 |
| m17link_apps | 17,993 |
| core/radio | 15,241 |
| core/m17link | 10,838 |
| core/dmr | 9,408 |
| drivers/modem | 7,486 |
| core/m17hd | 1,632 |
| core/settings | 1,542 |
| core/debuglink | 1,352 |
| core/input | 892 |
| core/m17 | 834 |
| core/hostlink | 684 |
| drivers/display | 640 |
| core/codeplug | 555 |
| core/crash | 538 |

## Largest flash symbols

| Bytes | Section | Symbol | Module |
|---|---|---|---|
| 34,961 | `.rodata` | `lang_en_text` | core/ui |
| 29,942 | `.rodata` | `lang_he_text` | core/ui |
| 29,480 | `.rodata` | `app_start.str1.1` | (merged string literals) |
| 15,034 | `.rodata` | `jbmono_16x32_bits` | core/ui |
| 8,319 | `.rodata` | `jbmono_12x24_bits` | core/ui |
| 6,804 | `.rodata` | `jbmono_9x18_bits` | core/ui |
| 4,596 | `.text` | `radio_sm_request` | core/radio |
| 4,168 | `.text` | `radio_sm_poll` | core/radio |
| 4,120 | `.text` | `debuglink_view_section` | core/debuglink |
| 4,032 | `.rodata` | `jbmono_8x16_bits` | core/ui |
| 3,792 | `.text` | `c2fx_lpc_analyze` | third_party/c2fx |
| 3,702 | `.text` | `dmr_call_poll` | core/dmr |
| 3,660 | `.text` | `ui_app_tick` | core/ui |
| 3,376 | `.text` | `handle` | core/debuglink |
| 3,192 | `.rodata` | `jbmono_6x12_bits` | core/ui |
| 3,104 | `.text` | `.flashfunc` | platform/hrc7000 |
| 3,008 | `.text` | `gps_draw` | core/ui |
| 2,612 | `.text` | `sin_quadrant_q30` | third_party/c2fx |
| 2,518 | `.rodata` | `m17h_16x32_bits` | core/ui |
| 2,508 | `.text` | `hot.mbe_synth_conceal` | core/mbe |
| 2,488 | `.text` | `dual_pane` | core/ui |
| 2,420 | `.text` | `c2fx_levinson_q52` | third_party/c2fx |
| 2,292 | `.text` | `ui_dual_tick` | core/ui |
| 2,292 | `.text` | `ambeVoiceAudioBlock` | core/dmr |
| 2,215 | `.rodata` | `debuglink_view_section.str1.1` | (merged string literals) |
| 2,200 | `.text` | `m17VoiceAudioBlock` | core/m17 |
| 2,168 | `.text` | `m17_tnc_host_bytes` | core/m17link |
| 2,128 | `.text` | `ui_app_key` | core/ui |
| 2,122 | `.text` | `c2fx_envelope` | third_party/c2fx |
| 2,120 | `.text` | `mi_draw` | core/m17link |
| 2,108 | `.text` | `ui_draw_top` | core/ui |
| 2,050 | `.text` | `ui_draw_home` | core/ui |
| 2,048 | `.rodata` | `mbe_cos_tab` | core/mbe |
| 2,048 | `.rodata` | `cos512` | m17link_codec |
| 1,942 | `.text` | `debuglink_radio_feature_op` | core/debuglink |
| 1,916 | `.text` | `c2fx_pitch_coarse` | third_party/c2fx |
| 1,888 | `.text` | `in_draw` | core/m17link |
| 1,828 | `.text` | `cps_fast_cmd` | core/cps |
| 1,804 | `.text` | `chats_draw` | core/m17link |
| 1,780 | `.text` | `ui_svc_setting_set` | core/ui |
| 1,732 | `.text` | `text` | core/ui |
| 1,717 | `.rodata` | `str1.1` | (merged string literals) |
| 1,663 | `.rodata` | `debuglink_view_dmr_data.str1.1` | (merged string literals) |
| 1,636 | `.text` | `m17hd_raw_feed` | core/m17hd |
| 1,622 | `.text` | `m17l_apps_poll` | m17link_apps |
| 1,564 | `.text` | `c2fx_pitch_hz` | third_party/c2fx |
| 1,480 | `.text` | `debuglink_view_dmr` | core/debuglink |
| 1,472 | `.text` | `m17hd_self_step` | core/m17hd |
| 1,466 | `.text` | `radio_sm_tick` | core/radio |
| 1,448 | `.ramfunc` | `.ramfunc` | drivers/modem |
| 1,436 | `.text` | `c2x1600_envelope` | m17link_codec |
| 1,422 | `.ramfunc` | `hrc7000_dmr_isr_sys` | drivers/modem |
| 1,420 | `.text` | `aplm_rx_packet` | m17link_apps |
| 1,404 | `.text` | `radio_sm_init` | core/radio |
| 1,376 | `.text` | `draw_dmr_call` | core/ui |
| 1,356 | `.text` | `dmrDataServiceTick` | core/dmr |
| 1,352 | `.rodata` | `m17h_12x24_bits` | core/ui |
| 1,348 | `.text` | `ui_draw_home_dual` | core/ui |
| 1,336 | `.text` | `m17hd_rx_unit` | core/m17hd |
| 1,324 | `.text` | `run_draw` | core/m17link |

## Largest RAM symbols

| Bytes | Section | Symbol | Module |
|---|---|---|---|
| 34,100 | `.bss` | `fb_words` | core/ui |
| 33,696 | `.rtos_heap` | `.rtos_heap` | platform/hrc7000 |
| 8,192 | `.bss` | `pool` | m17link_apps |
| 8,100 | `.bss` | `app` | m17link_apps |
| 7,896 | `.bss` | `codec_mem` | core/radio |
| 7,168 | `.bss` | `state` | platform/hrc7000 |
| 5,376 | `.bss` | `port` | core/m17link |
| 2,804 | `.ram_lo` | `.ram_lo` | core/radio |
| 2,720 | `.ram_lo` | `.ram_lo` | core/dmr |
| 2,352 | `.bss` | `eng` | platform/hrc7000 |
| 1,872 | `.ram_lo` | `.ram_lo` | core/dmr |
| 1,280 | `.bss` | `spk_q` | platform/hrc7000 |
| 1,280 | `.bss` | `row_hash` | core/ui |
| 1,052 | `.bss` | `s` | core/dmr |
| 1,032 | `.bss` | `reply` | core/debuglink |
| 1,024 | `.bss` | `rx_buf` | platform/hrc7000 |
| 1,024 | `.bss` | `fault_stack` | platform/hrc7000 |
| 884 | `.bss` | `m17_msg_tx` | core/radio |
| 832 | `.bss` | `ui_st` | core/ui |
| 764 | `.bss` | `t.19` | core/ui |
| 672 | `.bss` | `inbox` | core/radio |
| 640 | `.bss` | `mic_blk` | platform/hrc7000 |
| 640 | `.bss` | `line` | drivers/display |
| 604 | `.bss` | `view` | core/ui |
| 604 | `.bss` | `ui_svc_view` | core/ui |
| 604 | `.bss` | `shared_view` | core/radio |
| 604 | `.bss` | `mixed.5` | core/ui |
| 604 | `.bss` | `hostlink_view` | core/hostlink |
| 512 | `.bss` | `lq` | m17link_apps |
| 508 | `.bss` | `at` | core/m17link |
| 480 | `.bss` | `recent` | core/ui |
| 480 | `.bss` | `evq` | core/dmr |
| 480 | `.bss` | `body_u` | core/m17link |
| 434 | `.bss` | `w` | core/ui |
| 420 | `.bss` | `engine` | core/input |
| 412 | `.bss` | `st_copy` | core/radio |
| 412 | `.bss` | `saved` | core/settings |
| 412 | `.bss` | `live` | core/settings |
| 412 | `.bss` | `before` | core/settings |
| 408 | `.bss` | `rxq` | core/dmr |
| 384 | `.bss` | `zq` | core/ui |
| 384 | `.bss` | `rx` | platform/hrc7000 |
| 373 | `.bss` | `image` | drivers/cal |
| 360 | `.bss` | `t.47` | core/ui |
| 356 | `.bss` | `mail` | core/m17hd |
| 344 | `.data` | `settings` | core/ui |
| 320 | `.bss` | `ts.1` | m17link_apps |
| 320 | `.bss` | `scaled.1` | core/dmr |
| 320 | `.bss` | `pcmbuf` | platform/hrc7000 |
| 320 | `.bss` | `mic.0` | platform/hrc7000 |
| 320 | `.bss` | `cb_diag_pcm` | core/m17 |
| 300 | `.bss` | `t` | core/m17link |
| 288 | `.bss` | `stats` | core/dmr |
| 288 | `.bss` | `events` | core/ui |
| 280 | `.bss` | `snap` | core/ui |
| 256 | `.bss` | `soft_rec` | core/crash |
| 256 | `.bss` | `r.1` | core/settings |
| 256 | `.bss` | `r.0` | platform/hrc7000 |
| 256 | `.bss` | `last` | core/crash |
| 256 | `.bss` | `hrc_irq_table` | platform/hrc7000 |

## Largest modem SRAM symbols

| Bytes | Section | Symbol | Module |
|---|---|---|---|
| 4,352 | `.modem_bss` | `.modem_bss` | core/storage |
| 2,048 | `.modem_bss` | `.modem_bss` | core/debuglink |
| 2,048 | `.modem_bss` | `.modem_bss` | core/cps |
| 792 | `.modem_bss` | `.modem_bss` | core/ui |
| 768 | `.modem_bss` | `.modem_bss` | core/codeplug |
| 628 | `.modem_bss` | `.modem_bss` | core/m17link |
| 308 | `.modem_bss` | `.modem_bss` | core/m17link |
| 256 | `.modem_bss` | `.modem_bss` | core/settings |
