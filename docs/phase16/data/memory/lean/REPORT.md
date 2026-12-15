# Memory analysis: m17link-lean

ELF `firmware/_work/pr/build/m17link-m17link-lean/rfoundry_dm32.elf`, SHA256 of the image `cc6f62618144acf5bb4c61916c1b2896df5eb5a85152b41ffcf5cdb0c20b335f`.

Accounting: **OK**
Cross-check with `csky-elf-size`: agrees.

| Region | Used | Length | Free | % |
|---|---:|---:|---:|---:|
| FLASH | 642,520 | 901,120 | 258,600 | 71.3 |
| RAM | 164,632 | 211,456 | 46,824 | 77.86 |
| MODEM_BSS | 6,144 | 12,128 | 5,984 | 50.66 |

| Part | Bytes |
|---|---:|
| flash_text | 466,524 |
| flash_rodata | 164,520 |
| flash_ramfunc_load | 10,292 |
| flash_data_load | 1,184 |
| flash_padding | 1,400 |
| ram_vectors | 512 |
| ram_ramfunc | 10,292 |
| ram_lo | 9,596 |
| ram_data | 1,184 |
| ram_bss | 109,892 |
| ram_heap | 33,152 |
| ram_padding | 456 |
| ram_unattributed | 748 |
| flash_unattributed | 55,422 |

## By subsystem

| Subsystem | RAM | Modem RAM | Flash | .text | .rodata |
|---|---:|---:|---:|---:|---:|
| UI | 53,117 | 0 | 247,351 | 133,350 | 113,603 |
| RTOS | 35,852 | 0 | 9,274 | 9,190 | 80 |
| DMR | 13,515 | 0 | 43,116 | 42,210 | 841 |
| Hardware drivers | 11,316 | 0 | 30,239 | 27,498 | 2,733 |
| Audio | 10,181 | 0 | 6,591 | 5,862 | 720 |
| Codec2 | 7,937 | 0 | 34,715 | 29,850 | 4,865 |
| M17 | 7,631 | 0 | 46,310 | 44,892 | 1,416 |
| Messenger | 6,552 | 0 | 15,257 | 14,968 | 289 |
| Radio core | 5,939 | 0 | 42,345 | 41,218 | 977 |
| Diagnostics | 4,356 | 0 | 34,018 | 31,436 | 2,582 |
| Storage | 3,505 | 4,096 | 24,361 | 24,138 | 163 |
| HostLink | 2,223 | 2,048 | 18,193 | 17,092 | 1,097 |
| C runtime | 784 | 0 | 34,887 | 32,830 | 1,601 |
| GPS | 653 | 0 | 10,831 | 10,476 | 347 |
| Hebrew | 434 | 0 | 11,893 | 4,876 | 7,017 |
| Analog FM | 136 | 0 | 3,756 | 3,222 | 532 |
| Broadcast FM | 41 | 0 | 2,186 | 2,086 | 100 |
| Other | 4 | 0 | 92 | 92 | 0 |
| AM | 0 | 0 | 206 | 206 | 0 |
| Band Scope | 0 | 0 | 4 | 4 | 0 |
| Merged strings | 0 | 0 | 25,495 | 0 | 25,495 |

## Top 100 RAM consumers

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 34,100 | .bss | `fb_words` | core/ui/gfx.o | UI |
| 2 | 33,152 | .rtos_heap | `ucHeap` | platform/hrc7000/main.o | RTOS |
| 3 | 7,896 | .bss | `static_codec` | core/radio/radio_m17.o | Codec2 |
| 4 | 7,168 | .bss | `state` | platform/hrc7000/vocoder.o | Audio |
| 5 | 5,200 | .bss | `port` | core/m17link/m17link_rf.o | M17 |
| 6 | 5,024 | .bss | `app` | m17link_apps/m17l_rf_glue.o | Messenger |
| 7 | 2,804 | .ram_lo | `sm` | core/radio/radio_task.o | Radio core |
| 8 | 2,720 | .ram_lo | `txBursts (+2)` | core/dmr/dmrDataService.o | DMR |
| 9 | 2,352 | .bss | `eng` | platform/hrc7000/dmr_glue.o | DMR |
| 10 | 2,048 | .ram_lo | `_Irq_Stack_Size` | <linker script> | RTOS |
| 11 | 2,048 | .bss | `ring` | core/debuglink/dlog.o | Diagnostics |
| 12 | 1,872 | .ram_lo | `dmrDataRxPacket (+2)` | core/dmr/dmrData.o | DMR |
| 13 | 1,448 | .ramfunc | `boundary (+12)` | drivers/modem/hrc7000/hrc7000_air.o | Hardware drivers |
| 14 | 1,422 | .ramfunc | `hrc7000_dmr_isr_sys` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 15 | 1,280 | .bss | `row_hash` | core/ui/gfx.o | UI |
| 16 | 1,280 | .bss | `spk_q` | platform/hrc7000/audio_pcm.o | Audio |
| 17 | 1,238 | .ramfunc | `hrc7000_dmr_isr_timeslot` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 18 | 1,052 | .bss | `s` | core/dmr/call/dmr_call.o | DMR |
| 19 | 1,032 | .bss | `reply` | core/debuglink/debuglink.o | Diagnostics |
| 20 | 1,024 | .bss | `fault_stack` | platform/hrc7000/irq.o | Hardware drivers |
| 21 | 1,024 | .bss | `rx_buf` | platform/hrc7000/uart.o | HostLink |
| 22 | 872 | .bss | `m17_msg_tx` | core/radio/radio_task.o | Radio core |
| 23 | 832 | .bss | `ui_st` | core/ui/ui_app.o | UI |
| 24 | 768 | .bss | `scan_blk` | core/codeplug/codeplug.o | Storage |
| 25 | 764 | .bss | `t.21` | core/ui/ui_menus.o | UI |
| 26 | 672 | .bss | `inbox` | core/radio/radio_m17.o | M17 |
| 27 | 640 | .bss | `mic_blk` | platform/hrc7000/audio_pcm.o | Audio |
| 28 | 640 | .bss | `line` | drivers/display/st7789/st7789.o | Hardware drivers |
| 29 | 604 | .bss | `shared_view` | core/radio/radio_task.o | Radio core |
| 30 | 604 | .bss | `view` | core/ui/ui.o | UI |
| 31 | 604 | .bss | `mixed.5` | core/ui/ui_dual.o | UI |
| 32 | 604 | .bss | `ui_svc_view` | core/ui/ui_svc_storage.o | UI |
| 33 | 604 | .bss | `hostlink_view` | core/hostlink/hostlink_view.o | HostLink |
| 34 | 604 | .bss | `view` | core/m17link/m17link_rf.o | M17 |
| 35 | 512 | .vectors | `vectors` | platform/hrc7000/irq.o | Hardware drivers |
| 36 | 512 | .bss | `lq` | m17link_apps/m17l_rf_glue.o | Messenger |
| 37 | 500 | .ramfunc | `arm` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 38 | 500 | .ramfunc | `hrc7000_dmr_tx_begin` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 39 | 480 | .bss | `recent` | core/ui/ui_app.o | UI |
| 40 | 480 | .bss | `evq` | core/dmr/call/dmr_call.o | DMR |
| 41 | 460 | .ramfunc | `hrc_clock_init (+5)` | platform/hrc7000/clock.o | Hardware drivers |
| 42 | 434 | .bss | `w` | core/ui/m17h_text.o | Hebrew |
| 43 | 432 | .bss | `picks` | core/ui/ui_menus.o | UI |
| 44 | 420 | .bss | `engine` | core/input/input_task.o | UI |
| 45 | 412 | .bss | `st_copy` | core/radio/radio_sm.o | Radio core |
| 46 | 412 | .bss | `before` | core/settings/settings.o | Storage |
| 47 | 412 | .bss | `saved` | core/settings/settings.o | Storage |
| 48 | 412 | .bss | `live` | core/settings/settings.o | Storage |
| 49 | 408 | .bss | `rxq` | core/dmr/ambe/ambeVoice.o | DMR |
| 50 | 400 | .bss | `body_text` | core/m17link/m17link_ui.o | UI |
| 51 | 384 | .bss | `zq` | core/ui/ui_svc_storage.o | UI |
| 52 | 384 | .bss | `rx` | platform/hrc7000/gps_hrc.o | GPS |
| 53 | 373 | .bss | `image` | drivers/cal/baofeng/baofeng_cal.o | Hardware drivers |
| 54 | 364 | .data | `__global_locale` | libc.a(libc_a-locale.o) | C runtime |
| 55 | 360 | .bss | `t.49` | core/ui/ui_menus.o | UI |
| 56 | 360 | .bss | `key_label` | core/ui/ui_menus.o | UI |
| 57 | 344 | .data | `settings` | core/ui/ui_svc_stub.o | UI |
| 58 | 320 | .bss | `scaled.1` | core/dmr/ambe/ambeVoice.o | DMR |
| 59 | 320 | .bss | `ts.1` | m17link_apps/m17l_rf_glue.o | Messenger |
| 60 | 320 | .bss | `mic.0` | platform/hrc7000/audio_pcm.o | Audio |
| 61 | 320 | .bss | `pcmbuf` | platform/hrc7000/vocoder.o | Audio |
| 62 | 316 | .bss | `__sf (+1)` | libc.a(libc_a-findfp.o) | C runtime |
| 63 | 288 | .bss | `events` | core/ui/ui_app.o | UI |
| 64 | 288 | .bss | `stats` | core/dmr/dmrDataService.o | DMR |
| 65 | 280 | .bss | `snap` | core/ui/ui_dual.o | UI |
| 66 | 256 | .bss | `filter_idx` | core/ui/ui_app.o | UI |
| 67 | 256 | .bss | `r.1` | core/settings/settings.o | Storage |
| 68 | 256 | .bss | `slot_buf` | core/settings/settings.o | Storage |
| 69 | 256 | .bss | `region_slot` | core/storage/storage.o | Storage |
| 70 | 256 | .bss | `last` | core/crash/crash.o | Diagnostics |
| 71 | 256 | .bss | `soft_rec` | core/crash/crash_capture.o | Diagnostics |
| 72 | 256 | .bss | `r.0` | platform/hrc7000/crash_hrc.o | Diagnostics |
| 73 | 256 | .bss | `hrc_irq_table` | platform/hrc7000/irq.o | Hardware drivers |
| 74 | 252 | .ramfunc | `` | platform/hrc7000/freertos/portasm.o | RTOS |
| 75 | 238 | .ramfunc | `hrc7000_dmr_poll` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 76 | 236 | .bss | `qsync` | m17link_apps/m17l_rf_glue.o | Messenger |
| 77 | 232 | .bss | `p` | core/position/position.o | GPS |
| 78 | 220 | .bss | `t.51` | core/ui/ui_menus.o | UI |
| 79 | 220 | .bss | `qsync_out` | m17link_apps/m17l_rf_glue.o | Messenger |
| 80 | 212 | .bss | `mailbox` | core/dmr/dmrDataService.o | DMR |
| 81 | 207 | .bss | `message_buffer` | core/ui/ui_menus.o | UI |
| 82 | 204 | .bss | `s` | core/cps/cps_fast.o | HostLink |
| 83 | 204 | .bss | `h_val` | core/m17link/m17link_ui.o | UI |
| 84 | 200 | .bss | `t.17` | core/ui/ui_menus.o | UI |
| 85 | 200 | .bss | `t.50` | core/ui/ui_menus.o | UI |
| 86 | 198 | .ramfunc | `tx_finish` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 87 | 192 | .ramfunc | `hrc7000_dmr_decode` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 88 | 192 | .bss | `keymap_next` | core/input/input_task.o | UI |
| 89 | 192 | .bss | `keymap_live` | core/input/input_task.o | UI |
| 90 | 188 | .bss | `ui_message_scratch` | core/ui/ui_app.o | UI |
| 91 | 184 | .ramfunc | `chip_rx_restart` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 92 | 180 | .bss | `dual_zone_scratch` | core/radio/radio_sm.o | Radio core |
| 93 | 180 | .bss | `z.14` | core/ui/ui_app.o | UI |
| 94 | 180 | .bss | `pick_z` | core/ui/ui_dual.o | UI |
| 95 | 180 | .bss | `z` | core/ui/ui_dual.o | UI |
| 96 | 180 | .bss | `zone` | core/ui/ui_find.o | UI |
| 97 | 180 | .bss | `z.9` | core/ui/ui_menus.o | UI |
| 98 | 180 | .bss | `z.11` | core/ui/ui_menus.o | UI |
| 99 | 180 | .bss | `z.23` | core/ui/ui_menus.o | UI |
| 100 | 180 | .bss | `z.28` | core/ui/ui_menus.o | UI |

## Top 100 flash consumers

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 33,978 | .rodata | `lang_he_text` | core/ui/i18n.o | UI |
| 2 | 25,125 | .rodata | `app_start.str1.1` | core/app/app.o | Merged strings |
| 3 | 23,432 | .rodata | `lang_en_text` | core/ui/i18n.o | UI |
| 4 | 15,034 | .rodata | `jbmono_16x32_bits` | core/ui/fonts.o | UI |
| 5 | 8,319 | .rodata | `jbmono_12x24_bits` | core/ui/fonts.o | UI |
| 6 | 6,804 | .rodata | `jbmono_9x18_bits` | core/ui/fonts.o | UI |
| 7 | 6,736 | .text | `_svfprintf_r` | libc.a(libc_a-svfprintf.o) | C runtime |
| 8 | 4,684 | .text | `_dtoa_r (+1)` | libc.a(libc_a-dtoa.o) | C runtime |
| 9 | 4,568 | .text | `radio_sm_request` | core/radio/radio_sm.o | Radio core |
| 10 | 4,060 | .text | `debuglink_view_section` | core/debuglink/debuglink_view.o | Diagnostics |
| 11 | 4,032 | .rodata | `jbmono_8x16_bits` | core/ui/fonts.o | UI |
| 12 | 3,994 | .text | `radio_sm_poll` | core/radio/radio_sm.o | Radio core |
| 13 | 3,792 | .text | `c2fx_lpc_analyze` | third_party/c2fx/src/c2fx_analysis.o | Codec2 |
| 14 | 3,702 | .text | `dmr_call_poll` | core/dmr/call/dmr_call.o | DMR |
| 15 | 3,656 | .text | `ui_app_tick` | core/ui/ui_app.o | UI |
| 16 | 3,440 | .text | `_vfiprintf_r (+2)` | libc.a(libc_a-vfiprintf.o) | C runtime |
| 17 | 3,376 | .text | `handle` | core/debuglink/debuglink.o | Diagnostics |
| 18 | 3,192 | .rodata | `jbmono_6x12_bits` | core/ui/fonts.o | UI |
| 19 | 3,104 | .text | `hrc_dmr_stats_line (+29)` | platform/hrc7000/dmr_glue.o | DMR |
| 20 | 3,008 | .text | `gps_draw` | core/ui/ui_gps.o | GPS |
| 21 | 2,890 | .text | `__multiply (+18)` | libc.a(libc_a-mprec.o) | C runtime |
| 22 | 2,612 | .text | `sin_quadrant_q30` | third_party/c2fx/src/c2fx_lpc.o | Codec2 |
| 23 | 2,518 | .rodata | `m17h_16x32_bits` | core/ui/m17h_font.o | Hebrew |
| 24 | 2,488 | .text | `dual_pane` | core/ui/ui_screens.o | UI |
| 25 | 2,420 | .text | `c2fx_levinson_q52` | third_party/c2fx/src/c2fx_analysis.o | Codec2 |
| 26 | 2,292 | .text | `ui_dual_tick` | core/ui/ui_dual.o | UI |
| 27 | 2,292 | .text | `ambeVoiceAudioBlock` | core/dmr/ambe/ambeVoice.o | DMR |
| 28 | 2,122 | .text | `c2fx_envelope` | third_party/c2fx/src/c2fx_envelope.o | Codec2 |
| 29 | 2,120 | .text | `ui_app_key` | core/ui/ui_app.o | UI |
| 30 | 2,048 | .rodata | `cos512` | m17link_codec/c2x1600_env.o | Codec2 |
| 31 | 2,044 | .text | `m17VoiceAudioBlock` | core/m17/m17Voice.o | M17 |
| 32 | 2,028 | .text | `ui_draw_top` | core/ui/ui_screens.o | UI |
| 33 | 2,006 | .text | `ui_draw_home` | core/ui/ui_screens.o | UI |
| 34 | 1,942 | .text | `debuglink_radio_feature_op` | core/debuglink/debuglink_view_radio.o | Diagnostics |
| 35 | 1,916 | .text | `c2fx_pitch_coarse` | third_party/c2fx/src/c2fx_pitch.o | Codec2 |
| 36 | 1,880 | .text | `m17_tnc_host_bytes` | core/m17link/m17_tnc.o | HostLink |
| 37 | 1,828 | .text | `cps_fast_cmd` | core/cps/cps_fast.o | HostLink |
| 38 | 1,780 | .text | `ui_svc_setting_set` | core/ui/ui_svc_storage.o | UI |
| 39 | 1,772 | .text | `in_draw` | core/m17link/m17link_ui.o | UI |
| 40 | 1,732 | .text | `text` | core/ui/gfx.o | UI |
| 41 | 1,570 | .text | `two_way_long_needle (+3)` | libc.a(libc_a-strstr.o) | C runtime |
| 42 | 1,564 | .text | `c2fx_pitch_hz` | third_party/c2fx/src/c2fx_pitch.o | Codec2 |
| 43 | 1,480 | .text | `debuglink_view_dmr` | core/debuglink/debuglink_view_dmr.o | Diagnostics |
| 44 | 1,460 | .text | `m17l_home_draw` | core/ui/m17l_home.o | UI |
| 45 | 1,448 | .ramfunc | `boundary (+12)` | drivers/modem/hrc7000/hrc7000_air.o | Hardware drivers |
| 46 | 1,436 | .text | `c2x1600_envelope` | m17link_codec/c2x1600_env.o | Codec2 |
| 47 | 1,422 | .ramfunc | `hrc7000_dmr_isr_sys` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 48 | 1,420 | .text | `radio_sm_tick` | core/radio/radio_sm.o | Radio core |
| 49 | 1,376 | .text | `radio_sm_init` | core/radio/radio_sm.o | Radio core |
| 50 | 1,376 | .text | `draw_dmr_call` | core/ui/ui_screens.o | UI |
| 51 | 1,356 | .text | `dmrDataServiceTick` | core/dmr/dmrDataService.o | DMR |
| 52 | 1,352 | .rodata | `m17h_12x24_bits` | core/ui/m17h_font.o | Hebrew |
| 53 | 1,348 | .text | `ui_draw_home_dual` | core/ui/ui_screens.o | UI |
| 54 | 1,320 | .text | `dm32_diag_line` | boards/dm32/diag_dm32.o | Diagnostics |
| 55 | 1,308 | .text | `dmrDataRxBurst` | core/dmr/dmrData.o | DMR |
| 56 | 1,296 | .text | `ui_draw_list` | core/ui/ui_screens.o | UI |
| 57 | 1,264 | .text | `draw_talk` | core/ui/ui_screens.o | UI |
| 58 | 1,246 | .text | `handle` | core/cps/cps_openfw.o | HostLink |
| 59 | 1,238 | .ramfunc | `hrc7000_dmr_isr_timeslot` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 60 | 1,232 | .text | `ui_dual_view` | core/ui/ui_dual.o | UI |
| 61 | 1,220 | .text | `c2x1600_decode_half` | m17link_codec/c2x1600.o | Codec2 |
| 62 | 1,204 | .text | `chinfo_item` | core/ui/ui_menus.o | UI |
| 63 | 1,176 | .text | `text_key_fn` | core/ui/ui_menus.o | UI |
| 64 | 1,172 | .text | `dmr_follow` | core/radio/radio_sm.o | Radio core |
| 65 | 1,168 | .text | `m17_bench_run` | core/m17/m17_bench.o | M17 |
| 66 | 1,164 | .text | `draw_chips` | core/ui/ui_screens.o | UI |
| 67 | 1,154 | .rodata | `m17h_9x18_bits` | core/ui/m17h_font.o | Hebrew |
| 68 | 1,136 | .text | `debuglink_view_radio` | core/debuglink/debuglink_view_radio.o | Diagnostics |
| 69 | 1,104 | .text | `chinfo_key` | core/ui/ui_menus.o | UI |
| 70 | 1,092 | .text | `debuglink_view_dmr_data` | core/debuglink/debuglink_dmr_data.o | Diagnostics |
| 71 | 1,080 | .text | `m17h_levels` | core/ui/m17h_text.o | Hebrew |
| 72 | 1,072 | .text | `ui_quick_key` | core/ui/ui_app.o | UI |
| 73 | 1,052 | .text | `trim_draw` | core/ui/ui_menus.o | UI |
| 74 | 1,044 | .text | `air_softmodem_rx` | core/air/air_softmodem.o | M17 |
| 75 | 1,040 | .text | `m17l_apps_view` | m17link_apps/m17l_apps.o | Messenger |
| 76 | 1,012 | .text | `ui_draw_hint` | core/ui/ui_screens.o | UI |
| 77 | 1,010 | .text | `radio_m17_poll` | core/radio/radio_m17.o | M17 |
| 78 | 998 | .text | `tune` | core/radio/radio_sm.o | Radio core |
| 79 | 992 | .text | `handlePacket.constprop.0` | core/dmr/dmrDataService.o | DMR |
| 80 | 968 | .text | `c2fx_synth_hop` | third_party/c2fx/src/c2fx_synth.o | Codec2 |
| 81 | 956 | .text | `__divdi3` | libgcc.a(_divdi3.o) | C runtime |
| 82 | 944 | .text | `nmea_sky_sentence` | core/position/nmea_sky.o | GPS |
| 83 | 922 | .text | `m17_engine_tx_read` | core/m17/m17_engine.o | M17 |
| 84 | 914 | .text | `ui_quick_tile` | core/ui/ui_screens.o | UI |
| 85 | 908 | .text | `ipTransmit` | core/dmr/dmrDataService.o | DMR |
| 86 | 900 | .text | `rx_head` | core/m17/m17_air.o | M17 |
| 87 | 896 | .text | `ml_body` | core/ui/ui_menus.o | UI |
| 88 | 880 | .text | `ptt_down` | core/radio/radio_sm.o | Radio core |
| 89 | 868 | .text | `hostlink_task` | core/hostlink/hostlink.o | HostLink |
| 90 | 852 | .text | `chinfo_select` | core/ui/ui_menus.o | UI |
| 91 | 852 | .text | `m17l_lt_rx` | m17link_apps/m17l_lt.o | M17 |
| 92 | 848 | .text | `codeplug_kv_write` | core/codeplug/codeplug_kv.o | Storage |
| 93 | 840 | .text | `__udivdi3` | libgcc.a(_udivdi3.o) | C runtime |
| 94 | 838 | .text | `setting_get_flash` | core/ui/ui_svc_storage.o | UI |
| 95 | 836 | .text | `draw_place` | core/ui/ui_screens.o | UI |
| 96 | 836 | .text | `debuglink_cmd_dmr_data` | core/debuglink/debuglink_dmr_data.o | Diagnostics |
| 97 | 824 | .text | `sync_match` | core/air/air_framer.o | M17 |
| 98 | 812 | .text | `quick_activate` | core/ui/ui_app.o | UI |
| 99 | 804 | .text | `m17l_apps_poll` | m17link_apps/m17l_apps.o | Messenger |
| 100 | 804 | .text | `c2fx_lsp_to_lpc` | third_party/c2fx/src/c2fx_lpc.o | Codec2 |

## Largest functions

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 6,736 | .text | `_svfprintf_r` | libc.a(libc_a-svfprintf.o) | C runtime |
| 2 | 4,684 | .text | `_dtoa_r (+1)` | libc.a(libc_a-dtoa.o) | C runtime |
| 3 | 4,568 | .text | `radio_sm_request` | core/radio/radio_sm.o | Radio core |
| 4 | 4,060 | .text | `debuglink_view_section` | core/debuglink/debuglink_view.o | Diagnostics |
| 5 | 3,994 | .text | `radio_sm_poll` | core/radio/radio_sm.o | Radio core |
| 6 | 3,792 | .text | `c2fx_lpc_analyze` | third_party/c2fx/src/c2fx_analysis.o | Codec2 |
| 7 | 3,702 | .text | `dmr_call_poll` | core/dmr/call/dmr_call.o | DMR |
| 8 | 3,656 | .text | `ui_app_tick` | core/ui/ui_app.o | UI |
| 9 | 3,440 | .text | `_vfiprintf_r (+2)` | libc.a(libc_a-vfiprintf.o) | C runtime |
| 10 | 3,376 | .text | `handle` | core/debuglink/debuglink.o | Diagnostics |
| 11 | 3,104 | .text | `hrc_dmr_stats_line (+29)` | platform/hrc7000/dmr_glue.o | DMR |
| 12 | 3,008 | .text | `gps_draw` | core/ui/ui_gps.o | GPS |
| 13 | 2,890 | .text | `__multiply (+18)` | libc.a(libc_a-mprec.o) | C runtime |
| 14 | 2,612 | .text | `sin_quadrant_q30` | third_party/c2fx/src/c2fx_lpc.o | Codec2 |
| 15 | 2,488 | .text | `dual_pane` | core/ui/ui_screens.o | UI |
| 16 | 2,420 | .text | `c2fx_levinson_q52` | third_party/c2fx/src/c2fx_analysis.o | Codec2 |
| 17 | 2,292 | .text | `ui_dual_tick` | core/ui/ui_dual.o | UI |
| 18 | 2,292 | .text | `ambeVoiceAudioBlock` | core/dmr/ambe/ambeVoice.o | DMR |
| 19 | 2,122 | .text | `c2fx_envelope` | third_party/c2fx/src/c2fx_envelope.o | Codec2 |
| 20 | 2,120 | .text | `ui_app_key` | core/ui/ui_app.o | UI |
| 21 | 2,044 | .text | `m17VoiceAudioBlock` | core/m17/m17Voice.o | M17 |
| 22 | 2,028 | .text | `ui_draw_top` | core/ui/ui_screens.o | UI |
| 23 | 2,006 | .text | `ui_draw_home` | core/ui/ui_screens.o | UI |
| 24 | 1,942 | .text | `debuglink_radio_feature_op` | core/debuglink/debuglink_view_radio.o | Diagnostics |
| 25 | 1,916 | .text | `c2fx_pitch_coarse` | third_party/c2fx/src/c2fx_pitch.o | Codec2 |
| 26 | 1,880 | .text | `m17_tnc_host_bytes` | core/m17link/m17_tnc.o | HostLink |
| 27 | 1,828 | .text | `cps_fast_cmd` | core/cps/cps_fast.o | HostLink |
| 28 | 1,780 | .text | `ui_svc_setting_set` | core/ui/ui_svc_storage.o | UI |
| 29 | 1,772 | .text | `in_draw` | core/m17link/m17link_ui.o | UI |
| 30 | 1,732 | .text | `text` | core/ui/gfx.o | UI |
| 31 | 1,570 | .text | `two_way_long_needle (+3)` | libc.a(libc_a-strstr.o) | C runtime |
| 32 | 1,564 | .text | `c2fx_pitch_hz` | third_party/c2fx/src/c2fx_pitch.o | Codec2 |
| 33 | 1,480 | .text | `debuglink_view_dmr` | core/debuglink/debuglink_view_dmr.o | Diagnostics |
| 34 | 1,460 | .text | `m17l_home_draw` | core/ui/m17l_home.o | UI |
| 35 | 1,448 | .ramfunc | `boundary (+12)` | drivers/modem/hrc7000/hrc7000_air.o | Hardware drivers |
| 36 | 1,436 | .text | `c2x1600_envelope` | m17link_codec/c2x1600_env.o | Codec2 |
| 37 | 1,422 | .ramfunc | `hrc7000_dmr_isr_sys` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 38 | 1,420 | .text | `radio_sm_tick` | core/radio/radio_sm.o | Radio core |
| 39 | 1,376 | .text | `radio_sm_init` | core/radio/radio_sm.o | Radio core |
| 40 | 1,376 | .text | `draw_dmr_call` | core/ui/ui_screens.o | UI |

## Read-only tables

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 33,978 | .rodata | `lang_he_text` | core/ui/i18n.o | UI |
| 2 | 25,125 | .rodata | `app_start.str1.1` | core/app/app.o | Merged strings |
| 3 | 23,432 | .rodata | `lang_en_text` | core/ui/i18n.o | UI |
| 4 | 15,034 | .rodata | `jbmono_16x32_bits` | core/ui/fonts.o | UI |
| 5 | 8,319 | .rodata | `jbmono_12x24_bits` | core/ui/fonts.o | UI |
| 6 | 6,804 | .rodata | `jbmono_9x18_bits` | core/ui/fonts.o | UI |
| 7 | 4,032 | .rodata | `jbmono_8x16_bits` | core/ui/fonts.o | UI |
| 8 | 3,192 | .rodata | `jbmono_6x12_bits` | core/ui/fonts.o | UI |
| 9 | 2,518 | .rodata | `m17h_16x32_bits` | core/ui/m17h_font.o | Hebrew |
| 10 | 2,048 | .rodata | `cos512` | m17link_codec/c2x1600_env.o | Codec2 |
| 11 | 1,352 | .rodata | `m17h_12x24_bits` | core/ui/m17h_font.o | Hebrew |
| 12 | 1,154 | .rodata | `m17h_9x18_bits` | core/ui/m17h_font.o | Hebrew |
| 13 | 740 | .rodata | `spleen_5x8_bits` | core/ui/fonts.o | UI |
| 14 | 716 | .rodata | `build_off` | core/hostlink/build_info.o | HostLink |
| 15 | 670 | .rodata | `m17h_8x16_bits` | core/ui/m17h_font.o | Hebrew |
| 16 | 640 | .rodata | `c2fx_lsp_tab` | third_party/c2fx/src/tables/c2_3200_tab.o | Codec2 |
| 17 | 604 | .rodata | `view_none` | core/ui/ui_app.o | UI |
| 18 | 582 | .rodata | `m17l_logo_rle` | core/ui/m17l_splash.o | UI |
| 19 | 538 | .rodata | `m17h_6x12_bits` | core/ui/m17h_font.o | Hebrew |
| 20 | 514 | .rodata | `mbe_sin_tab` | core/mbe/mbe_tab.o | Codec2 |
| 21 | 504 | .rodata | `s_keys` | core/ui/ui_menus.o | UI |
| 22 | 480 | .rodata | `ui_svc_apply` | core/ui/ui_svc_radio.o | UI |
| 23 | 416 | .rodata | `lang_en_off` | core/ui/i18n.o | UI |
| 24 | 412 | .rodata | `ui_svc_setting_set` | core/ui/ui_svc_storage.o | UI |
| 25 | 402 | .rodata | `lang_he_off` | core/ui/i18n.o | UI |
| 26 | 390 | .rodata | `jbmono_16x32_index` | core/ui/fonts.o | UI |
| 27 | 390 | .rodata | `jbmono_9x18_index` | core/ui/fonts.o | UI |
| 28 | 390 | .rodata | `jbmono_12x24_index` | core/ui/fonts.o | UI |
| 29 | 390 | .rodata | `jbmono_8x16_index` | core/ui/fonts.o | UI |
| 30 | 390 | .rodata | `jbmono_6x12_index` | core/ui/fonts.o | UI |
| 31 | 388 | .rodata | `blanks.1 (+1)` | libc.a(libc_a-svfprintf.o) | C runtime |
| 32 | 388 | .rodata | `blanks.1 (+1)` | libc.a(libc_a-vfiprintf.o) | C runtime |
| 33 | 376 | .rodata | `ui_scr` | core/ui/ui_menus.o | UI |
| 34 | 364 | .rodata | `setting_get_flash` | core/ui/ui_svc_storage.o | UI |
| 35 | 326 | .rodata | `str1.4` | libc.a(libc_a-svfprintf.o) | Merged strings |
| 36 | 312 | .rodata | `s_talk` | core/ui/ui_menus.o | UI |
| 37 | 312 | .rodata | `gps_rows` | core/ui/ui_screens.o | UI |
| 38 | 292 | .rodata | `__mprec_tens (+3)` | libc.a(libc_a-mprec.o) | C runtime |
| 39 | 288 | .rodata | `s_sound` | core/ui/ui_menus.o | UI |
| 40 | 280 | .rodata | `debuglink_radio_feature_op` | core/debuglink/debuglink_view_radio.o | Diagnostics |

## Initialized writable data (.data)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 364 | .data | `__global_locale` | libc.a(libc_a-locale.o) | C runtime |
| 2 | 344 | .data | `settings` | core/ui/ui_svc_stub.o | UI |
| 3 | 148 | .data | `rec` | core/radio/m17link_csma_diag.o | Radio core |
| 4 | 80 | .data | `_impure_data (+1)` | libc.a(libc_a-impure.o) | C runtime |
| 5 | 40 | .data | `hrc_flash_spi0` | platform/hrc7000/flash_spi0.o | Storage |
| 6 | 28 | .data | `settings` | core/dmr/dmrDataService.o | DMR |
| 7 | 24 | .data | `soft_hold` | platform/hrc7000/dmr_glue.o | DMR |
| 8 | 16 | .data | `inj` | core/input/input_task.o | UI |
| 9 | 12 | .data | `nor` | platform/hrc7000/flash_spi0.o | Storage |
| 10 | 12 | .data | `__sglue` | libc.a(libc_a-findfp.o) | C runtime |
| 11 | 8 | .data | `c_dst` | core/m17link/m17link_ui.o | UI |
| 12 | 4 | .data | `switch_hold` | core/input/input_task.o | UI |
| 13 | 4 | .data | `fl_base` | core/codeplug/codeplug.o | Storage |
| 14 | 4 | .data | `ee_base` | core/codeplug/codeplug.o | Storage |
| 15 | 4 | .data | `enc_opts` | core/dmr/ambe/ambeVoice.o | DMR |
| 16 | 4 | .data | `unlock_fn` | core/position/position.o | GPS |
| 17 | 4 | .data | `lock_fn` | core/position/position.o | GPS |
| 18 | 4 | .data | `hrc_fault_sp` | platform/hrc7000/irq.o | Hardware drivers |
| 19 | 4 | .data | `enc_flags` | platform/hrc7000/vocoder.o | Audio |
| 20 | 4 | .data | `ulCriticalNesting` | platform/hrc7000/freertos/port.o | RTOS |
| 21 | 4 | .data | `source` | drivers/cal/baofeng/baofeng_cal.o | Hardware drivers |
| 22 | 2 | .data | `knob_last` | core/ui/ui_app.o | UI |
| 23 | 2 | .data | `zone_cached` | core/ui/ui_menus.o | UI |
| 24 | 2 | .data | `long_now` | core/input/input_task.o | UI |
| 25 | 2 | .data | `tone_stale` | core/dmr/ambe/ambeVoice.o | Analog FM |
| 26 | 2 | .data | `spk_gain_q8` | core/dmr/ambe/ambeVoice.o | DMR |
| 27 | 2 | .data | `mic_gain_q8` | core/dmr/ambe/ambeVoice.o | DMR |
| 28 | 2 | .data | `spk_gain_q8` | core/m17/m17Voice.o | M17 |
| 29 | 2 | .data | `lt_interval_s` | core/m17link/m17link_ui.o | UI |
| 30 | 2 | .data | `lt_count` | core/m17link/m17link_ui.o | UI |
| 31 | 2 | .data | `spk_gain` | platform/hrc7000/audio_pcm.o | Audio |
| 32 | 2 | .data | `txGuardMs` | core/dmr/dmrDataService.o | DMR |
| 33 | 1 | .data | `lead_target` | core/radio/beep.o | Audio |
| 34 | 1 | .data | `mic_step` | core/radio/mic_gain.o | Radio core |
| 35 | 1 | .data | `master_power` | core/radio/radio_sm.o | Radio core |
| 36 | 1 | .data | `text_base` | core/ui/gfx.o | UI |
| 37 | 1 | .data | `last_index` | core/ui/gfx.o | UI |
| 38 | 1 | .data | `key_light_now` | core/ui/ui.o | UI |
| 39 | 1 | .data | `backlight_now` | core/ui/ui.o | UI |
| 40 | 1 | .data | `dirty` | core/ui/ui_app.o | UI |

## Modem SRAM (.modem_bss)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 4,096 | .modem_bss | `buffer` | core/storage/storage.o | Storage |
| 2 | 2,048 | .modem_bss | `req` | core/cps/cps_openfw.o | HostLink |

## Queue storage (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 2,048 | .bss | `ring` | core/debuglink/dlog.o | Diagnostics |
| 2 | 1,280 | .bss | `spk_q` | platform/hrc7000/audio_pcm.o | Audio |
| 3 | 480 | .bss | `evq` | core/dmr/call/dmr_call.o | DMR |
| 4 | 408 | .bss | `rxq` | core/dmr/ambe/ambeVoice.o | DMR |
| 5 | 128 | .bss | `hs_ring` | core/radio/radio_m17.o | M17 |
| 6 | 120 | .bss | `replyQueue` | core/dmr/dmrDataService.o | DMR |
| 7 | 102 | .ramfunc | `hrc7000_dmr_tx_queue` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 8 | 80 | .bss | `txq` | core/dmr/ambe/ambeVoice.o | DMR |
| 9 | 36 | .ramfunc | `tx_queue` | platform/hrc7000/dmr_glue.o | DMR |
| 10 | 32 | .ramfunc | `hrc7000_dmr_tx_queue_space` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 11 | 32 | .ramfunc | `tx_queue_space` | platform/hrc7000/dmr_glue.o | DMR |
| 12 | 8 | .bss | `tick_ring` | core/dmr/call/dmr_call.o | DMR |
| 13 | 4 | .bss | `evq_drops_base` | core/dmr/call/dmr_call.o | DMR |
| 14 | 4 | .bss | `evq_drops` | core/dmr/call/dmr_call.o | DMR |
| 15 | 4 | .bss | `ring_on_air` | platform/hrc7000/audio_pcm.o | Audio |
| 16 | 4 | .bss | `fifo_poll_at` | platform/hrc7000/audio_pcm.o | Audio |
| 17 | 4 | .bss | `fifo_ready_at` | platform/hrc7000/audio_pcm.o | Audio |
| 18 | 4 | .bss | `xTimerQueue` | third_party/FreeRTOS-Kernel/timers.o | RTOS |
| 19 | 2 | .data | `spk_gain_q8` | core/dmr/ambe/ambeVoice.o | DMR |
| 20 | 2 | .data | `mic_gain_q8` | core/dmr/ambe/ambeVoice.o | DMR |
| 21 | 2 | .data | `spk_gain_q8` | core/m17/m17Voice.o | M17 |
| 22 | 1 | .bss | `zone_queued.8` | core/ui/ui_app.o | UI |
| 23 | 1 | .bss | `evq_tail` | core/dmr/call/dmr_call.o | DMR |
| 24 | 1 | .bss | `evq_head` | core/dmr/call/dmr_call.o | DMR |
| 25 | 1 | .bss | `ring_want` | platform/hrc7000/audio_pcm.o | Audio |

## Protocol state (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 5,200 | .bss | `port` | core/m17link/m17link_rf.o | M17 |
| 2 | 5,024 | .bss | `app` | m17link_apps/m17l_rf_glue.o | Messenger |
| 3 | 2,720 | .ram_lo | `txBursts (+2)` | core/dmr/dmrDataService.o | DMR |
| 4 | 2,352 | .bss | `eng` | platform/hrc7000/dmr_glue.o | DMR |
| 5 | 1,872 | .ram_lo | `dmrDataRxPacket (+2)` | core/dmr/dmrData.o | DMR |
| 6 | 1,052 | .bss | `s` | core/dmr/call/dmr_call.o | DMR |
| 7 | 1,024 | .bss | `rx_buf` | platform/hrc7000/uart.o | HostLink |
| 8 | 672 | .bss | `inbox` | core/radio/radio_m17.o | M17 |
| 9 | 604 | .bss | `hostlink_view` | core/hostlink/hostlink_view.o | HostLink |
| 10 | 604 | .bss | `view` | core/m17link/m17link_rf.o | M17 |
| 11 | 512 | .bss | `lq` | m17link_apps/m17l_rf_glue.o | Messenger |
| 12 | 480 | .bss | `evq` | core/dmr/call/dmr_call.o | DMR |
| 13 | 408 | .bss | `rxq` | core/dmr/ambe/ambeVoice.o | DMR |
| 14 | 320 | .bss | `scaled.1` | core/dmr/ambe/ambeVoice.o | DMR |
| 15 | 320 | .bss | `ts.1` | m17link_apps/m17l_rf_glue.o | Messenger |
| 16 | 288 | .bss | `stats` | core/dmr/dmrDataService.o | DMR |
| 17 | 236 | .bss | `qsync` | m17link_apps/m17l_rf_glue.o | Messenger |
| 18 | 220 | .bss | `qsync_out` | m17link_apps/m17l_rf_glue.o | Messenger |
| 19 | 212 | .bss | `mailbox` | core/dmr/dmrDataService.o | DMR |
| 20 | 204 | .bss | `s` | core/cps/cps_fast.o | HostLink |
| 21 | 176 | .bss | `inbox_message` | core/ui/ui_svc_data.o | Messenger |
| 22 | 176 | .bss | `sms` | core/dmr/dmrDataService.o | DMR |
| 23 | 172 | .ramfunc | `set_div.constprop.0 (+2)` | platform/hrc7000/uart.o | HostLink |
| 24 | 160 | .bss | `stats` | core/dmr/call/dmr_call.o | DMR |
| 25 | 148 | .ram_lo | `packet_rx_snap (+3)` | core/radio/radio_m17.o | M17 |

## Audio buffers (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 7,168 | .bss | `state` | platform/hrc7000/vocoder.o | Audio |
| 2 | 1,280 | .bss | `spk_q` | platform/hrc7000/audio_pcm.o | Audio |
| 3 | 640 | .bss | `mic_blk` | platform/hrc7000/audio_pcm.o | Audio |
| 4 | 320 | .bss | `mic.0` | platform/hrc7000/audio_pcm.o | Audio |
| 5 | 320 | .bss | `pcmbuf` | platform/hrc7000/vocoder.o | Audio |
| 6 | 144 | .bss | `bitbuf` | platform/hrc7000/vocoder.o | Audio |
| 7 | 128 | .bss | `cb_mic_hist` | core/m17/m17Voice.o | M17 |
| 8 | 80 | .bss | `cust` | core/radio/beep.o | Audio |
| 9 | 64 | .bss | `mic_level_hist` | core/dmr/ambe/ambeVoice.o | DMR |
| 10 | 42 | .bss | `mic_zc_hist` | core/dmr/ambe/ambeVoice.o | DMR |
| 11 | 32 | .bss | `cb_gen` | core/radio/beep.o | Audio |
| 12 | 32 | .bss | `stats` | core/radio/beep.o | Audio |
| 13 | 13 | .bss | `id.1` | platform/hrc7000/vocoder.o | Audio |
| 14 | 12 | .bss | `cb_spk_limit` | core/dmr/ambe/ambeVoice.o | DMR |
| 15 | 12 | .bss | `cb_spk_limit` | core/m17/m17Voice.o | M17 |
| 16 | 4 | .data | `enc_flags` | platform/hrc7000/vocoder.o | Audio |
| 17 | 4 | .bss | `last_now` | core/radio/beep.o | Audio |
| 18 | 4 | .bss | `warm_until` | core/radio/beep.o | Audio |
| 19 | 4 | .bss | `warm_since` | core/radio/beep.o | Audio |
| 20 | 4 | .bss | `seen_blocks` | core/radio/beep.o | Audio |
| 21 | 4 | .bss | `cb_blocks` | core/radio/beep.o | Audio |
| 22 | 4 | .bss | `aud` | core/radio/beep.o | Audio |
| 23 | 4 | .bss | `frames_done` | core/ui/gfx.o | UI |
| 24 | 4 | .bss | `frames_begun` | core/ui/gfx.o | UI |
| 25 | 4 | .bss | `mic_gate` | core/dmr/ambe/ambeVoice.o | DMR |

## Network buffers (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 1,872 | .ram_lo | `dmrDataRxPacket (+2)` | core/dmr/dmrData.o | DMR |
| 2 | 184 | .ramfunc | `chip_rx_restart` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 3 | 148 | .ram_lo | `packet_rx_snap (+3)` | core/radio/radio_m17.o | M17 |
| 4 | 144 | .bss | `udpReq` | core/dmr/dmrDataService.o | DMR |
| 5 | 140 | .bss | `ipx` | core/dmr/dmrDataService.o | DMR |
| 6 | 16 | .bss | `ipTxStats` | core/dmr/dmrData.o | DMR |
| 7 | 4 | .bss | `clip_y1` | core/ui/gfx.o | UI |
| 8 | 4 | .bss | `clip_x1` | core/ui/gfx.o | UI |
| 9 | 4 | .bss | `clip_y0` | core/ui/gfx.o | UI |
| 10 | 4 | .bss | `clip_x0` | core/ui/gfx.o | UI |
| 11 | 4 | .bss | `ui_strip_draws` | core/ui/ui_screens.o | UI |
| 12 | 2 | .bss | `ipIdentification` | core/dmr/dmrData.o | DMR |
| 13 | 1 | .data | `ipConfirmedRate` | core/dmr/dmrDataService.o | DMR |
| 14 | 1 | .bss | `packet_tx_status` | core/radio/radio_m17.o | M17 |
| 15 | 1 | .bss | `strip_ok` | core/ui/ui_app.o | UI |
| 16 | 1 | .bss | `ui_strip_fill` | core/ui/ui_screens.o | UI |

## UI work areas (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 34,100 | .bss | `fb_words` | core/ui/gfx.o | UI |
| 2 | 1,280 | .bss | `row_hash` | core/ui/gfx.o | UI |
| 3 | 832 | .bss | `ui_st` | core/ui/ui_app.o | UI |
| 4 | 764 | .bss | `t.21` | core/ui/ui_menus.o | UI |
| 5 | 604 | .bss | `shared_view` | core/radio/radio_task.o | Radio core |
| 6 | 604 | .bss | `view` | core/ui/ui.o | UI |
| 7 | 604 | .bss | `mixed.5` | core/ui/ui_dual.o | UI |
| 8 | 604 | .bss | `ui_svc_view` | core/ui/ui_svc_storage.o | UI |
| 9 | 604 | .bss | `hostlink_view` | core/hostlink/hostlink_view.o | HostLink |
| 10 | 604 | .bss | `view` | core/m17link/m17link_rf.o | M17 |
| 11 | 480 | .bss | `recent` | core/ui/ui_app.o | UI |
| 12 | 434 | .bss | `w` | core/ui/m17h_text.o | Hebrew |
| 13 | 432 | .bss | `picks` | core/ui/ui_menus.o | UI |
| 14 | 420 | .bss | `engine` | core/input/input_task.o | UI |
| 15 | 400 | .bss | `body_text` | core/m17link/m17link_ui.o | UI |
| 16 | 384 | .bss | `zq` | core/ui/ui_svc_storage.o | UI |
| 17 | 360 | .bss | `t.49` | core/ui/ui_menus.o | UI |
| 18 | 360 | .bss | `key_label` | core/ui/ui_menus.o | UI |
| 19 | 344 | .data | `settings` | core/ui/ui_svc_stub.o | UI |
| 20 | 288 | .bss | `events` | core/ui/ui_app.o | UI |
| 21 | 280 | .bss | `snap` | core/ui/ui_dual.o | UI |
| 22 | 256 | .bss | `filter_idx` | core/ui/ui_app.o | UI |
| 23 | 220 | .bss | `t.51` | core/ui/ui_menus.o | UI |
| 24 | 207 | .bss | `message_buffer` | core/ui/ui_menus.o | UI |
| 25 | 204 | .bss | `h_val` | core/m17link/m17link_ui.o | UI |

## GPS resources (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 384 | .bss | `rx` | platform/hrc7000/gps_hrc.o | GPS |
| 2 | 232 | .bss | `p` | core/position/position.o | GPS |
| 3 | 8 | .bss | `pos_digits` | core/ui/ui_position.o | GPS |
| 4 | 4 | .data | `unlock_fn` | core/position/position.o | GPS |
| 5 | 4 | .data | `lock_fn` | core/position/position.o | GPS |
| 6 | 4 | .bss | `pos_stored` | core/ui/ui_position.o | GPS |
| 7 | 4 | .bss | `task` | platform/hrc7000/gps_hrc.o | GPS |
| 8 | 4 | .bss | `power` | platform/hrc7000/gps_hrc.o | GPS |
| 9 | 4 | .bss | `cfg` | platform/hrc7000/gps_hrc.o | GPS |
| 10 | 1 | .bss | `page` | core/ui/ui_gps.o | GPS |
| 11 | 1 | .bss | `pos_neg` | core/ui/ui_position.o | GPS |
| 12 | 1 | .bss | `pos_n` | core/ui/ui_position.o | GPS |
| 13 | 1 | .bss | `pos_editing` | core/ui/ui_position.o | GPS |
| 14 | 1 | .bss | `present` | platform/hrc7000/gps_hrc.o | GPS |

## Codec2 resources (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 7,896 | .bss | `static_codec` | core/radio/radio_m17.o | Codec2 |
| 2 | 20 | .bss | `m17_codec_port_calls` | core/mbe/m17_codec_port.o | Codec2 |
| 3 | 20 | .bss | `m17_codec_port_cycles` | core/mbe/m17_codec_port.o | Codec2 |
| 4 | 1 | .bss | `m17_codec_port_profile` | core/mbe/m17_codec_port.o | Codec2 |
