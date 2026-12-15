# Memory analysis: m17link-integration

ELF `firmware/_work/pr/build/m17link-m17link-integration/rfoundry_dm32.elf`, SHA256 of the image `4fde89f1e7e978681b84e00b51bd846c7e1a5e33dcd1ceff53685be62820bcf5`.

Accounting: **OK**
Cross-check with `csky-elf-size`: agrees.

| Region | Used | Length | Free | % |
|---|---:|---:|---:|---:|
| FLASH | 758,716 | 901,120 | 142,404 | 84.2 |
| RAM | 184,520 | 211,456 | 26,936 | 87.26 |
| MODEM_BSS | 6,144 | 12,128 | 5,984 | 50.66 |

| Part | Bytes |
|---|---:|
| flash_text | 559,696 |
| flash_rodata | 187,320 |
| flash_ramfunc_load | 10,292 |
| flash_data_load | 1,408 |
| flash_padding | 1,694 |
| ram_vectors | 512 |
| ram_ramfunc | 10,292 |
| ram_lo | 16,556 |
| ram_data | 1,408 |
| ram_bss | 122,600 |
| ram_heap | 33,152 |
| ram_padding | 523 |
| ram_unattributed | 750 |
| flash_unattributed | 67,503 |

## By subsystem

| Subsystem | RAM | Modem RAM | Flash | .text | .rodata |
|---|---:|---:|---:|---:|---:|
| UI | 53,826 | 0 | 256,346 | 138,638 | 117,307 |
| RTOS | 35,852 | 0 | 9,298 | 9,214 | 80 |
| DMR | 16,442 | 0 | 69,218 | 67,274 | 1,876 |
| Networking | 14,024 | 0 | 61,508 | 50,562 | 10,738 |
| Hardware drivers | 11,316 | 0 | 30,239 | 27,498 | 2,733 |
| Audio | 10,181 | 0 | 6,591 | 5,862 | 720 |
| Codec2 | 7,937 | 0 | 34,715 | 29,850 | 4,865 |
| M17 | 7,655 | 0 | 46,326 | 44,908 | 1,416 |
| Radio core | 7,528 | 0 | 46,903 | 45,772 | 981 |
| Messenger | 7,044 | 0 | 15,687 | 15,378 | 309 |
| Diagnostics | 4,356 | 0 | 35,853 | 33,170 | 2,683 |
| Storage | 3,533 | 4,096 | 26,089 | 25,866 | 163 |
| HostLink | 2,250 | 2,048 | 18,828 | 17,754 | 1,069 |
| C runtime | 784 | 0 | 36,903 | 34,830 | 1,617 |
| GPS | 653 | 0 | 10,871 | 10,516 | 347 |
| Hebrew | 434 | 0 | 11,893 | 4,876 | 7,017 |
| Analog FM | 136 | 0 | 3,756 | 3,222 | 532 |
| Broadcast FM | 41 | 0 | 2,186 | 2,086 | 100 |
| Other | 4 | 0 | 92 | 92 | 0 |
| Band Scope | 1 | 0 | 886 | 826 | 60 |
| AM | 0 | 0 | 206 | 206 | 0 |
| Merged strings | 0 | 0 | 32,628 | 0 | 32,628 |

## Top 100 RAM consumers

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 34,100 | .bss | `fb_words` | core/ui/gfx.o | UI |
| 2 | 33,152 | .rtos_heap | `ucHeap` | platform/hrc7000/main.o | RTOS |
| 3 | 7,896 | .bss | `static_codec` | core/radio/radio_m17.o | Codec2 |
| 4 | 7,168 | .bss | `state` | platform/hrc7000/vocoder.o | Audio |
| 5 | 5,516 | .bss | `app` | m17link_apps/m17l_rf_glue.o | Messenger |
| 6 | 5,200 | .bss | `port` | core/m17link/m17link_rf.o | M17 |
| 7 | 3,524 | .ram_lo | `sm` | core/radio/radio_task.o | Radio core |
| 8 | 3,444 | .ram_lo | `conns` | core/net/tcp.o | Networking |
| 9 | 2,726 | .ram_lo | `txBursts (+2)` | core/dmr/dmrDataService.o | DMR |
| 10 | 2,352 | .bss | `eng` | platform/hrc7000/dmr_glue.o | DMR |
| 11 | 2,160 | .ram_lo | `dmrDataRxPacket (+3)` | core/dmr/dmrData.o | DMR |
| 12 | 2,048 | .ram_lo | `_Irq_Stack_Size` | <linker script> | RTOS |
| 13 | 2,048 | .bss | `ring` | core/debuglink/dlog.o | Diagnostics |
| 14 | 2,048 | .bss | `ring` | core/dmr/dmrAirQueue.o | DMR |
| 15 | 1,896 | .ram_lo | `up (+1)` | core/hostlink/hostlink_net.o | Networking |
| 16 | 1,536 | .bss | `buf` | core/net/http.o | Networking |
| 17 | 1,448 | .ramfunc | `boundary (+12)` | drivers/modem/hrc7000/hrc7000_air.o | Hardware drivers |
| 18 | 1,422 | .ramfunc | `hrc7000_dmr_isr_sys` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 19 | 1,280 | .bss | `row_hash` | core/ui/gfx.o | UI |
| 20 | 1,280 | .bss | `spk_q` | platform/hrc7000/audio_pcm.o | Audio |
| 21 | 1,238 | .ramfunc | `hrc7000_dmr_isr_timeslot` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 22 | 1,080 | .bss | `hc` | core/net/http.o | Networking |
| 23 | 1,076 | .bss | `s` | core/dmr/call/dmr_call.o | DMR |
| 24 | 1,032 | .bss | `reply` | core/debuglink/debuglink.o | Diagnostics |
| 25 | 1,024 | .bss | `fault_stack` | platform/hrc7000/irq.o | Hardware drivers |
| 26 | 1,024 | .bss | `rx_buf` | platform/hrc7000/uart.o | HostLink |
| 27 | 872 | .bss | `m17_msg_tx` | core/radio/radio_task.o | Radio core |
| 28 | 832 | .bss | `ui_st` | core/ui/ui_app.o | UI |
| 29 | 768 | .bss | `scan_blk` | core/codeplug/codeplug.o | Storage |
| 30 | 764 | .bss | `t.22` | core/ui/ui_menus.o | UI |
| 31 | 672 | .bss | `inbox` | core/radio/radio_m17.o | M17 |
| 32 | 640 | .bss | `mic_blk` | platform/hrc7000/audio_pcm.o | Audio |
| 33 | 640 | .bss | `line` | drivers/display/st7789/st7789.o | Hardware drivers |
| 34 | 640 | .bss | `json` | core/net/webctl.o | Networking |
| 35 | 628 | .bss | `shared_view` | core/radio/radio_task.o | Radio core |
| 36 | 628 | .bss | `view` | core/ui/ui.o | UI |
| 37 | 628 | .bss | `mixed.5` | core/ui/ui_dual.o | UI |
| 38 | 628 | .bss | `ui_svc_view` | core/ui/ui_svc_storage.o | UI |
| 39 | 628 | .bss | `hostlink_view` | core/hostlink/hostlink_view.o | HostLink |
| 40 | 628 | .bss | `view` | core/m17link/m17link_rf.o | M17 |
| 41 | 600 | .ram_lo | `tx` | core/dmr/ipGateway.o | Networking |
| 42 | 548 | .bss | `out` | core/snmp/snmp_agent.o | Networking |
| 43 | 536 | .bss | `out` | core/net/rigctld.o | Networking |
| 44 | 512 | .vectors | `vectors` | platform/hrc7000/irq.o | Hardware drivers |
| 45 | 512 | .bss | `lq` | m17link_apps/m17l_rf_glue.o | Messenger |
| 46 | 500 | .ramfunc | `arm` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 47 | 500 | .ramfunc | `hrc7000_dmr_tx_begin` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 48 | 480 | .bss | `recent` | core/ui/ui_app.o | UI |
| 49 | 480 | .bss | `evq` | core/dmr/call/dmr_call.o | DMR |
| 50 | 460 | .ramfunc | `hrc_clock_init (+5)` | platform/hrc7000/clock.o | Hardware drivers |
| 51 | 434 | .bss | `w` | core/ui/m17h_text.o | Hebrew |
| 52 | 432 | .bss | `picks` | core/ui/ui_menus.o | UI |
| 53 | 420 | .bss | `engine` | core/input/input_task.o | UI |
| 54 | 420 | .bss | `events` | core/snmp/snmp_agent.o | Networking |
| 55 | 412 | .bss | `st_copy` | core/radio/radio_sm.o | Radio core |
| 56 | 412 | .bss | `st.5` | core/ui/ui_svc_radio.o | UI |
| 57 | 412 | .bss | `before` | core/settings/settings.o | Storage |
| 58 | 412 | .bss | `saved` | core/settings/settings.o | Storage |
| 59 | 412 | .bss | `live` | core/settings/settings.o | Storage |
| 60 | 412 | .bss | `st` | core/snmp/snmp_agent.o | Networking |
| 61 | 408 | .bss | `rxq` | core/dmr/ambe/ambeVoice.o | DMR |
| 62 | 400 | .bss | `zq` | core/ui/ui_svc_storage.o | UI |
| 63 | 400 | .bss | `body_text` | core/m17link/m17link_ui.o | UI |
| 64 | 384 | .bss | `rx` | platform/hrc7000/gps_hrc.o | GPS |
| 65 | 373 | .bss | `image` | drivers/cal/baofeng/baofeng_cal.o | Hardware drivers |
| 66 | 364 | .data | `__global_locale` | libc.a(libc_a-locale.o) | C runtime |
| 67 | 360 | .bss | `t.52` | core/ui/ui_menus.o | UI |
| 68 | 360 | .bss | `key_label` | core/ui/ui_menus.o | UI |
| 69 | 344 | .data | `settings` | core/ui/ui_svc_stub.o | UI |
| 70 | 324 | .bss | `rf_out` | core/snmp/snmp_agent.o | Networking |
| 71 | 320 | .bss | `scaled.1` | core/dmr/ambe/ambeVoice.o | DMR |
| 72 | 320 | .bss | `ts.1` | m17link_apps/m17l_rf_glue.o | Messenger |
| 73 | 320 | .bss | `mic.0` | platform/hrc7000/audio_pcm.o | Audio |
| 74 | 320 | .bss | `pcmbuf` | platform/hrc7000/vocoder.o | Audio |
| 75 | 316 | .bss | `__sf (+1)` | libc.a(libc_a-findfp.o) | C runtime |
| 76 | 308 | .bss | `channel_keys` | core/radio/radio_aes.o | Radio core |
| 77 | 288 | .bss | `events` | core/ui/ui_app.o | UI |
| 78 | 288 | .bss | `snap` | core/ui/ui_dual.o | UI |
| 79 | 288 | .bss | `stats` | core/dmr/dmrDataService.o | DMR |
| 80 | 268 | .bss | `rf_req` | core/snmp/snmp_agent.o | Networking |
| 81 | 256 | .bss | `filter_idx` | core/ui/ui_app.o | UI |
| 82 | 256 | .bss | `r.1` | core/settings/settings.o | Storage |
| 83 | 256 | .bss | `slot_buf` | core/settings/settings.o | Storage |
| 84 | 256 | .bss | `region_slot` | core/storage/storage.o | Storage |
| 85 | 256 | .bss | `data` | core/snmp/snmp_agent.o | Networking |
| 86 | 256 | .bss | `last` | core/crash/crash.o | Diagnostics |
| 87 | 256 | .bss | `soft_rec` | core/crash/crash_capture.o | Diagnostics |
| 88 | 256 | .bss | `r.0` | platform/hrc7000/crash_hrc.o | Diagnostics |
| 89 | 256 | .bss | `hrc_irq_table` | platform/hrc7000/irq.o | Hardware drivers |
| 90 | 252 | .ramfunc | `` | platform/hrc7000/freertos/portasm.o | RTOS |
| 91 | 240 | .bss | `radio_roamd` | core/radio/radio_sm.o | Radio core |
| 92 | 240 | .bss | `shared_roamd` | core/radio/radio_task.o | Radio core |
| 93 | 238 | .ramfunc | `hrc7000_dmr_poll` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 94 | 236 | .bss | `qsync` | m17link_apps/m17l_rf_glue.o | Messenger |
| 95 | 232 | .bss | `p` | core/position/position.o | GPS |
| 96 | 220 | .bss | `t.54` | core/ui/ui_menus.o | UI |
| 97 | 220 | .bss | `qsync_out` | m17link_apps/m17l_rf_glue.o | Messenger |
| 98 | 212 | .bss | `mailbox` | core/dmr/dmrDataService.o | DMR |
| 99 | 207 | .bss | `message_buffer` | core/ui/ui_menus.o | UI |
| 100 | 204 | .bss | `s` | core/cps/cps_fast.o | HostLink |

## Top 100 flash consumers

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 35,761 | .rodata | `lang_he_text` | core/ui/i18n.o | UI |
| 2 | 32,250 | .rodata | `app_start.str1.1` | core/app/app.o | Merged strings |
| 3 | 24,661 | .rodata | `lang_en_text` | core/ui/i18n.o | UI |
| 4 | 15,034 | .rodata | `jbmono_16x32_bits` | core/ui/fonts.o | UI |
| 5 | 8,319 | .rodata | `jbmono_12x24_bits` | core/ui/fonts.o | UI |
| 6 | 6,924 | .rodata | `http_asset_0` | core/net/http.o | Networking |
| 7 | 6,804 | .rodata | `jbmono_9x18_bits` | core/ui/fonts.o | UI |
| 8 | 6,736 | .text | `_svfprintf_r` | libc.a(libc_a-svfprintf.o) | C runtime |
| 9 | 4,944 | .text | `radio_sm_request` | core/radio/radio_sm.o | Radio core |
| 10 | 4,814 | .text | `radio_sm_poll` | core/radio/radio_sm.o | Radio core |
| 11 | 4,684 | .text | `_dtoa_r (+1)` | libc.a(libc_a-dtoa.o) | C runtime |
| 12 | 4,280 | .text | `debuglink_view_section` | core/debuglink/debuglink_view.o | Diagnostics |
| 13 | 4,032 | .rodata | `jbmono_8x16_bits` | core/ui/fonts.o | UI |
| 14 | 3,846 | .text | `dmr_call_poll` | core/dmr/call/dmr_call.o | DMR |
| 15 | 3,792 | .text | `c2fx_lpc_analyze` | third_party/c2fx/src/c2fx_analysis.o | Codec2 |
| 16 | 3,756 | .text | `ui_app_tick` | core/ui/ui_app.o | UI |
| 17 | 3,440 | .text | `_vfiprintf_r (+2)` | libc.a(libc_a-vfiprintf.o) | C runtime |
| 18 | 3,412 | .text | `handle` | core/debuglink/debuglink.o | Diagnostics |
| 19 | 3,192 | .rodata | `jbmono_6x12_bits` | core/ui/fonts.o | UI |
| 20 | 3,104 | .text | `hrc_dmr_stats_line (+29)` | platform/hrc7000/dmr_glue.o | DMR |
| 21 | 3,008 | .text | `gps_draw` | core/ui/ui_gps.o | GPS |
| 22 | 2,890 | .text | `__multiply (+18)` | libc.a(libc_a-mprec.o) | C runtime |
| 23 | 2,612 | .text | `sin_quadrant_q30` | third_party/c2fx/src/c2fx_lpc.o | Codec2 |
| 24 | 2,580 | .text | `r_recv` | core/net/rigctld.o | Networking |
| 25 | 2,518 | .rodata | `m17h_16x32_bits` | core/ui/m17h_font.o | Hebrew |
| 26 | 2,488 | .text | `dual_pane` | core/ui/ui_screens.o | UI |
| 27 | 2,420 | .text | `c2fx_levinson_q52` | third_party/c2fx/src/c2fx_analysis.o | Codec2 |
| 28 | 2,300 | .text | `dmrDataServiceTick` | core/dmr/dmrDataService.o | DMR |
| 29 | 2,292 | .text | `ui_dual_tick` | core/ui/ui_dual.o | UI |
| 30 | 2,292 | .text | `ambeVoiceAudioBlock` | core/dmr/ambe/ambeVoice.o | DMR |
| 31 | 2,142 | .text | `roam_poll` | core/radio/roam.o | DMR |
| 32 | 2,122 | .text | `c2fx_envelope` | third_party/c2fx/src/c2fx_envelope.o | Codec2 |
| 33 | 2,120 | .text | `ui_app_key` | core/ui/ui_app.o | UI |
| 34 | 2,064 | .text | `ui_draw_top` | core/ui/ui_screens.o | UI |
| 35 | 2,048 | .rodata | `cos512` | m17link_codec/c2x1600_env.o | Codec2 |
| 36 | 2,044 | .text | `m17VoiceAudioBlock` | core/m17/m17Voice.o | M17 |
| 37 | 2,016 | .text | `mdnsReceive` | core/net/mdns.o | Networking |
| 38 | 2,006 | .text | `ui_draw_home` | core/ui/ui_screens.o | UI |
| 39 | 1,960 | .text | `handlePacket.constprop.0` | core/dmr/dmrDataService.o | DMR |
| 40 | 1,950 | .text | `debuglink_radio_feature_op` | core/debuglink/debuglink_view_radio.o | Diagnostics |
| 41 | 1,948 | .text | `ipGatewayEthernetIn` | core/dmr/ipGateway.o | Networking |
| 42 | 1,941 | .rodata | `http_asset_2` | core/net/http.o | Networking |
| 43 | 1,916 | .text | `c2fx_pitch_coarse` | third_party/c2fx/src/c2fx_pitch.o | Codec2 |
| 44 | 1,900 | .text | `ui_svc_setting_set` | core/ui/ui_svc_storage.o | UI |
| 45 | 1,880 | .text | `m17_tnc_host_bytes` | core/m17link/m17_tnc.o | HostLink |
| 46 | 1,840 | .text | `cps_fast_cmd` | core/cps/cps_fast.o | HostLink |
| 47 | 1,772 | .text | `in_draw` | core/m17link/m17link_ui.o | UI |
| 48 | 1,732 | .text | `text` | core/ui/gfx.o | UI |
| 49 | 1,722 | .text | `tcp_input_to` | core/net/tcp.o | Networking |
| 50 | 1,570 | .text | `two_way_long_needle (+3)` | libc.a(libc_a-strstr.o) | C runtime |
| 51 | 1,564 | .text | `c2fx_pitch_hz` | third_party/c2fx/src/c2fx_pitch.o | Codec2 |
| 52 | 1,552 | .text | `radio_sm_tick` | core/radio/radio_sm.o | Radio core |
| 53 | 1,484 | .text | `radio_sm_init` | core/radio/radio_sm.o | Radio core |
| 54 | 1,480 | .text | `debuglink_view_dmr` | core/debuglink/debuglink_view_dmr.o | Diagnostics |
| 55 | 1,460 | .text | `m17l_home_draw` | core/ui/m17l_home.o | UI |
| 56 | 1,448 | .ramfunc | `boundary (+12)` | drivers/modem/hrc7000/hrc7000_air.o | Hardware drivers |
| 57 | 1,444 | .text | `dispatch` | core/net/http.o | Networking |
| 58 | 1,436 | .text | `c2x1600_envelope` | m17link_codec/c2x1600_env.o | Codec2 |
| 59 | 1,422 | .ramfunc | `hrc7000_dmr_isr_sys` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 60 | 1,376 | .text | `draw_dmr_call` | core/ui/ui_screens.o | UI |
| 61 | 1,352 | .rodata | `m17h_12x24_bits` | core/ui/m17h_font.o | Hebrew |
| 62 | 1,348 | .text | `ui_draw_home_dual` | core/ui/ui_screens.o | UI |
| 63 | 1,346 | .text | `snmpProcess` | core/snmp/snmp.o | Networking |
| 64 | 1,320 | .text | `dm32_diag_line` | boards/dm32/diag_dm32.o | Diagnostics |
| 65 | 1,308 | .text | `dmrDataRxBurst` | core/dmr/dmrData.o | DMR |
| 66 | 1,296 | .text | `ui_draw_list` | core/ui/ui_screens.o | UI |
| 67 | 1,272 | .text | `draw_talk` | core/ui/ui_screens.o | UI |
| 68 | 1,268 | .text | `tftpReceive` | core/net/tftp.o | Networking |
| 69 | 1,260 | .text | `chinfo_item` | core/ui/ui_menus.o | UI |
| 70 | 1,248 | .text | `draw_chips` | core/ui/ui_screens.o | UI |
| 71 | 1,246 | .text | `handle` | core/cps/cps_openfw.o | HostLink |
| 72 | 1,238 | .ramfunc | `hrc7000_dmr_isr_timeslot` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 73 | 1,232 | .text | `ui_dual_view` | core/ui/ui_dual.o | UI |
| 74 | 1,220 | .text | `c2x1600_decode_half` | m17link_codec/c2x1600.o | Codec2 |
| 75 | 1,212 | .text | `webctl_poll` | core/net/webctl.o | Networking |
| 76 | 1,176 | .text | `text_key_fn` | core/ui/ui_menus.o | UI |
| 77 | 1,168 | .text | `m17_bench_run` | core/m17/m17_bench.o | M17 |
| 78 | 1,154 | .rodata | `m17h_9x18_bits` | core/ui/m17h_font.o | Hebrew |
| 79 | 1,136 | .text | `debuglink_view_radio` | core/debuglink/debuglink_view_radio.o | Diagnostics |
| 80 | 1,120 | .text | `m17l_apps_view` | m17link_apps/m17l_apps.o | Messenger |
| 81 | 1,118 | .text | `dmr_iddb_lookup` | core/codeplug/dmr_iddb.o | Storage |
| 82 | 1,104 | .text | `chinfo_key` | core/ui/ui_menus.o | UI |
| 83 | 1,092 | .text | `debuglink_view_dmr_data` | core/debuglink/debuglink_dmr_data.o | Diagnostics |
| 84 | 1,088 | .text | `mdnsTick` | core/net/mdns.o | Networking |
| 85 | 1,080 | .text | `m17h_levels` | core/ui/m17h_text.o | Hebrew |
| 86 | 1,072 | .text | `ui_quick_key` | core/ui/ui_app.o | UI |
| 87 | 1,062 | .text | `dmr_follow` | core/radio/radio_sm.o | Radio core |
| 88 | 1,052 | .text | `trim_draw` | core/ui/ui_menus.o | UI |
| 89 | 1,044 | .text | `air_softmodem_rx` | core/air/air_softmodem.o | M17 |
| 90 | 1,018 | .text | `debuglink_cmd_dmr_data` | core/debuglink/debuglink_dmr_data.o | Diagnostics |
| 91 | 1,012 | .text | `ui_draw_hint` | core/ui/ui_screens.o | UI |
| 92 | 1,010 | .text | `radio_m17_poll` | core/radio/radio_m17.o | M17 |
| 93 | 1,008 | .text | `webctl_recv` | core/net/webctl.o | Networking |
| 94 | 998 | .text | `tune` | core/radio/radio_sm.o | Radio core |
| 95 | 972 | .text | `ptt_down` | core/radio/radio_sm.o | Radio core |
| 96 | 968 | .text | `c2fx_synth_hop` | third_party/c2fx/src/c2fx_synth.o | Codec2 |
| 97 | 956 | .text | `__divdi3` | libgcc.a(_divdi3.o) | C runtime |
| 98 | 944 | .text | `nmea_sky_sentence` | core/position/nmea_sky.o | GPS |
| 99 | 928 | .text | `fsm_input.part.0` | core/net/ppp.o | Networking |
| 100 | 922 | .text | `m17_engine_tx_read` | core/m17/m17_engine.o | M17 |

## Largest functions

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 6,736 | .text | `_svfprintf_r` | libc.a(libc_a-svfprintf.o) | C runtime |
| 2 | 4,944 | .text | `radio_sm_request` | core/radio/radio_sm.o | Radio core |
| 3 | 4,814 | .text | `radio_sm_poll` | core/radio/radio_sm.o | Radio core |
| 4 | 4,684 | .text | `_dtoa_r (+1)` | libc.a(libc_a-dtoa.o) | C runtime |
| 5 | 4,280 | .text | `debuglink_view_section` | core/debuglink/debuglink_view.o | Diagnostics |
| 6 | 3,846 | .text | `dmr_call_poll` | core/dmr/call/dmr_call.o | DMR |
| 7 | 3,792 | .text | `c2fx_lpc_analyze` | third_party/c2fx/src/c2fx_analysis.o | Codec2 |
| 8 | 3,756 | .text | `ui_app_tick` | core/ui/ui_app.o | UI |
| 9 | 3,440 | .text | `_vfiprintf_r (+2)` | libc.a(libc_a-vfiprintf.o) | C runtime |
| 10 | 3,412 | .text | `handle` | core/debuglink/debuglink.o | Diagnostics |
| 11 | 3,104 | .text | `hrc_dmr_stats_line (+29)` | platform/hrc7000/dmr_glue.o | DMR |
| 12 | 3,008 | .text | `gps_draw` | core/ui/ui_gps.o | GPS |
| 13 | 2,890 | .text | `__multiply (+18)` | libc.a(libc_a-mprec.o) | C runtime |
| 14 | 2,612 | .text | `sin_quadrant_q30` | third_party/c2fx/src/c2fx_lpc.o | Codec2 |
| 15 | 2,580 | .text | `r_recv` | core/net/rigctld.o | Networking |
| 16 | 2,488 | .text | `dual_pane` | core/ui/ui_screens.o | UI |
| 17 | 2,420 | .text | `c2fx_levinson_q52` | third_party/c2fx/src/c2fx_analysis.o | Codec2 |
| 18 | 2,300 | .text | `dmrDataServiceTick` | core/dmr/dmrDataService.o | DMR |
| 19 | 2,292 | .text | `ui_dual_tick` | core/ui/ui_dual.o | UI |
| 20 | 2,292 | .text | `ambeVoiceAudioBlock` | core/dmr/ambe/ambeVoice.o | DMR |
| 21 | 2,142 | .text | `roam_poll` | core/radio/roam.o | DMR |
| 22 | 2,122 | .text | `c2fx_envelope` | third_party/c2fx/src/c2fx_envelope.o | Codec2 |
| 23 | 2,120 | .text | `ui_app_key` | core/ui/ui_app.o | UI |
| 24 | 2,064 | .text | `ui_draw_top` | core/ui/ui_screens.o | UI |
| 25 | 2,044 | .text | `m17VoiceAudioBlock` | core/m17/m17Voice.o | M17 |
| 26 | 2,016 | .text | `mdnsReceive` | core/net/mdns.o | Networking |
| 27 | 2,006 | .text | `ui_draw_home` | core/ui/ui_screens.o | UI |
| 28 | 1,960 | .text | `handlePacket.constprop.0` | core/dmr/dmrDataService.o | DMR |
| 29 | 1,950 | .text | `debuglink_radio_feature_op` | core/debuglink/debuglink_view_radio.o | Diagnostics |
| 30 | 1,948 | .text | `ipGatewayEthernetIn` | core/dmr/ipGateway.o | Networking |
| 31 | 1,916 | .text | `c2fx_pitch_coarse` | third_party/c2fx/src/c2fx_pitch.o | Codec2 |
| 32 | 1,900 | .text | `ui_svc_setting_set` | core/ui/ui_svc_storage.o | UI |
| 33 | 1,880 | .text | `m17_tnc_host_bytes` | core/m17link/m17_tnc.o | HostLink |
| 34 | 1,840 | .text | `cps_fast_cmd` | core/cps/cps_fast.o | HostLink |
| 35 | 1,772 | .text | `in_draw` | core/m17link/m17link_ui.o | UI |
| 36 | 1,732 | .text | `text` | core/ui/gfx.o | UI |
| 37 | 1,722 | .text | `tcp_input_to` | core/net/tcp.o | Networking |
| 38 | 1,570 | .text | `two_way_long_needle (+3)` | libc.a(libc_a-strstr.o) | C runtime |
| 39 | 1,564 | .text | `c2fx_pitch_hz` | third_party/c2fx/src/c2fx_pitch.o | Codec2 |
| 40 | 1,552 | .text | `radio_sm_tick` | core/radio/radio_sm.o | Radio core |

## Read-only tables

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 35,761 | .rodata | `lang_he_text` | core/ui/i18n.o | UI |
| 2 | 32,250 | .rodata | `app_start.str1.1` | core/app/app.o | Merged strings |
| 3 | 24,661 | .rodata | `lang_en_text` | core/ui/i18n.o | UI |
| 4 | 15,034 | .rodata | `jbmono_16x32_bits` | core/ui/fonts.o | UI |
| 5 | 8,319 | .rodata | `jbmono_12x24_bits` | core/ui/fonts.o | UI |
| 6 | 6,924 | .rodata | `http_asset_0` | core/net/http.o | Networking |
| 7 | 6,804 | .rodata | `jbmono_9x18_bits` | core/ui/fonts.o | UI |
| 8 | 4,032 | .rodata | `jbmono_8x16_bits` | core/ui/fonts.o | UI |
| 9 | 3,192 | .rodata | `jbmono_6x12_bits` | core/ui/fonts.o | UI |
| 10 | 2,518 | .rodata | `m17h_16x32_bits` | core/ui/m17h_font.o | Hebrew |
| 11 | 2,048 | .rodata | `cos512` | m17link_codec/c2x1600_env.o | Codec2 |
| 12 | 1,941 | .rodata | `http_asset_2` | core/net/http.o | Networking |
| 13 | 1,352 | .rodata | `m17h_12x24_bits` | core/ui/m17h_font.o | Hebrew |
| 14 | 1,154 | .rodata | `m17h_9x18_bits` | core/ui/m17h_font.o | Hebrew |
| 15 | 740 | .rodata | `spleen_5x8_bits` | core/ui/fonts.o | UI |
| 16 | 670 | .rodata | `m17h_8x16_bits` | core/ui/m17h_font.o | Hebrew |
| 17 | 640 | .rodata | `c2fx_lsp_tab` | third_party/c2fx/src/tables/c2_3200_tab.o | Codec2 |
| 18 | 628 | .rodata | `view_none` | core/ui/ui_app.o | UI |
| 19 | 582 | .rodata | `m17l_logo_rle` | core/ui/m17l_splash.o | UI |
| 20 | 564 | .rodata | `ui_svc_apply` | core/ui/ui_svc_radio.o | UI |
| 21 | 538 | .rodata | `m17h_6x12_bits` | core/ui/m17h_font.o | Hebrew |
| 22 | 514 | .rodata | `mbe_sin_tab` | core/mbe/mbe_tab.o | Codec2 |
| 23 | 512 | .rodata | `MOTOROLA_BP_KEYS` | core/dmr/dmrPrivacy.o | DMR |
| 24 | 504 | .rodata | `s_keys` | core/ui/ui_menus.o | UI |
| 25 | 504 | .rodata | `objects` | core/snmp/snmpMib.o | Networking |
| 26 | 461 | .rodata | `build_off` | core/hostlink/build_info.o | HostLink |
| 27 | 439 | .rodata | `features` | core/hostlink/build_info.o | HostLink |
| 28 | 416 | .rodata | `lang_en_off` | core/ui/i18n.o | UI |
| 29 | 412 | .rodata | `ui_svc_setting_set` | core/ui/ui_svc_storage.o | UI |
| 30 | 402 | .rodata | `lang_he_off` | core/ui/i18n.o | UI |
| 31 | 390 | .rodata | `jbmono_16x32_index` | core/ui/fonts.o | UI |
| 32 | 390 | .rodata | `jbmono_9x18_index` | core/ui/fonts.o | UI |
| 33 | 390 | .rodata | `jbmono_12x24_index` | core/ui/fonts.o | UI |
| 34 | 390 | .rodata | `jbmono_8x16_index` | core/ui/fonts.o | UI |
| 35 | 390 | .rodata | `jbmono_6x12_index` | core/ui/fonts.o | UI |
| 36 | 388 | .rodata | `blanks.1 (+1)` | libc.a(libc_a-svfprintf.o) | C runtime |
| 37 | 388 | .rodata | `blanks.1 (+1)` | libc.a(libc_a-vfiprintf.o) | C runtime |
| 38 | 380 | .rodata | `ui_scr` | core/ui/ui_menus.o | UI |
| 39 | 364 | .rodata | `setting_get_flash` | core/ui/ui_svc_storage.o | UI |
| 40 | 326 | .rodata | `str1.4` | libc.a(libc_a-svfprintf.o) | Merged strings |

## Initialized writable data (.data)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 364 | .data | `__global_locale` | libc.a(libc_a-locale.o) | C runtime |
| 2 | 344 | .data | `settings` | core/ui/ui_svc_stub.o | UI |
| 3 | 196 | .data | `w` | core/net/webctl.o | Networking |
| 4 | 148 | .data | `rec` | core/radio/m17link_csma_diag.o | Radio core |
| 5 | 80 | .data | `_impure_data (+1)` | libc.a(libc_a-impure.o) | C runtime |
| 6 | 40 | .data | `hrc_flash_spi0` | platform/hrc7000/flash_spi0.o | Storage |
| 7 | 28 | .data | `settings` | core/dmr/dmrDataService.o | DMR |
| 8 | 24 | .data | `soft_hold` | platform/hrc7000/dmr_glue.o | DMR |
| 9 | 16 | .data | `inj` | core/input/input_task.o | UI |
| 10 | 12 | .data | `nor` | platform/hrc7000/flash_spi0.o | Storage |
| 11 | 12 | .data | `__sglue` | libc.a(libc_a-findfp.o) | C runtime |
| 12 | 8 | .data | `c_dst` | core/m17link/m17link_ui.o | UI |
| 13 | 4 | .data | `switch_hold` | core/input/input_task.o | UI |
| 14 | 4 | .data | `fl_base` | core/codeplug/codeplug.o | Storage |
| 15 | 4 | .data | `ee_base` | core/codeplug/codeplug.o | Storage |
| 16 | 4 | .data | `enc_opts` | core/dmr/ambe/ambeVoice.o | DMR |
| 17 | 4 | .data | `unlock_fn` | core/position/position.o | GPS |
| 18 | 4 | .data | `lock_fn` | core/position/position.o | GPS |
| 19 | 4 | .data | `hrc_fault_sp` | platform/hrc7000/irq.o | Hardware drivers |
| 20 | 4 | .data | `enc_flags` | platform/hrc7000/vocoder.o | Audio |
| 21 | 4 | .data | `ulCriticalNesting` | platform/hrc7000/freertos/port.o | RTOS |
| 22 | 4 | .data | `source` | drivers/cal/baofeng/baofeng_cal.o | Hardware drivers |
| 23 | 4 | .data | `buf_owner` | core/net/http.o | Networking |
| 24 | 4 | .data | `ptt_owner` | core/net/rigctld.o | Networking |
| 25 | 2 | .data | `knob_last` | core/ui/ui_app.o | UI |
| 26 | 2 | .data | `zone_cached` | core/ui/ui_menus.o | UI |
| 27 | 2 | .data | `long_now` | core/input/input_task.o | UI |
| 28 | 2 | .data | `tone_stale` | core/dmr/ambe/ambeVoice.o | Analog FM |
| 29 | 2 | .data | `spk_gain_q8` | core/dmr/ambe/ambeVoice.o | DMR |
| 30 | 2 | .data | `mic_gain_q8` | core/dmr/ambe/ambeVoice.o | DMR |
| 31 | 2 | .data | `spk_gain_q8` | core/m17/m17Voice.o | M17 |
| 32 | 2 | .data | `lt_interval_s` | core/m17link/m17link_ui.o | UI |
| 33 | 2 | .data | `lt_count` | core/m17link/m17link_ui.o | UI |
| 34 | 2 | .data | `trap_port` | core/snmp/snmp_agent.o | Networking |
| 35 | 2 | .data | `spk_gain` | platform/hrc7000/audio_pcm.o | Audio |
| 36 | 2 | .data | `arsAckRefreshMinutes` | core/dmr/dmrDataService.o | DMR |
| 37 | 2 | .data | `txGuardMs` | core/dmr/dmrDataService.o | DMR |
| 38 | 1 | .data | `lead_target` | core/radio/beep.o | Audio |
| 39 | 1 | .data | `mic_step` | core/radio/mic_gain.o | Radio core |
| 40 | 1 | .data | `master_power` | core/radio/radio_sm.o | Radio core |

## Modem SRAM (.modem_bss)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 4,096 | .modem_bss | `buffer` | core/storage/storage.o | Storage |
| 2 | 2,048 | .modem_bss | `req` | core/cps/cps_openfw.o | HostLink |

## Queue storage (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 2,048 | .bss | `ring` | core/debuglink/dlog.o | Diagnostics |
| 2 | 2,048 | .bss | `ring` | core/dmr/dmrAirQueue.o | DMR |
| 3 | 1,280 | .bss | `spk_q` | platform/hrc7000/audio_pcm.o | Audio |
| 4 | 480 | .bss | `evq` | core/dmr/call/dmr_call.o | DMR |
| 5 | 408 | .bss | `rxq` | core/dmr/ambe/ambeVoice.o | DMR |
| 6 | 128 | .bss | `hs_ring` | core/radio/radio_m17.o | M17 |
| 7 | 120 | .bss | `replyQueue` | core/dmr/dmrDataService.o | DMR |
| 8 | 108 | .bss | `lrrpQueue` | core/dmr/dmrDataService.o | DMR |
| 9 | 102 | .ramfunc | `hrc7000_dmr_tx_queue` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 10 | 80 | .bss | `txq` | core/dmr/ambe/ambeVoice.o | DMR |
| 11 | 36 | .ramfunc | `tx_queue` | platform/hrc7000/dmr_glue.o | DMR |
| 12 | 32 | .ramfunc | `hrc7000_dmr_tx_queue_space` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 13 | 32 | .ramfunc | `tx_queue_space` | platform/hrc7000/dmr_glue.o | DMR |
| 14 | 8 | .bss | `tick_ring` | core/dmr/call/dmr_call.o | DMR |
| 15 | 4 | .bss | `evq_drops_base` | core/dmr/call/dmr_call.o | DMR |
| 16 | 4 | .bss | `evq_drops` | core/dmr/call/dmr_call.o | DMR |
| 17 | 4 | .bss | `ring_on_air` | platform/hrc7000/audio_pcm.o | Audio |
| 18 | 4 | .bss | `fifo_poll_at` | platform/hrc7000/audio_pcm.o | Audio |
| 19 | 4 | .bss | `fifo_ready_at` | platform/hrc7000/audio_pcm.o | Audio |
| 20 | 4 | .bss | `xTimerQueue` | third_party/FreeRTOS-Kernel/timers.o | RTOS |
| 21 | 2 | .data | `spk_gain_q8` | core/dmr/ambe/ambeVoice.o | DMR |
| 22 | 2 | .data | `mic_gain_q8` | core/dmr/ambe/ambeVoice.o | DMR |
| 23 | 2 | .data | `spk_gain_q8` | core/m17/m17Voice.o | M17 |
| 24 | 1 | .bss | `zone_queued.9` | core/ui/ui_app.o | UI |
| 25 | 1 | .bss | `evq_tail` | core/dmr/call/dmr_call.o | DMR |

## Protocol state (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 5,516 | .bss | `app` | m17link_apps/m17l_rf_glue.o | Messenger |
| 2 | 5,200 | .bss | `port` | core/m17link/m17link_rf.o | M17 |
| 3 | 2,726 | .ram_lo | `txBursts (+2)` | core/dmr/dmrDataService.o | DMR |
| 4 | 2,352 | .bss | `eng` | platform/hrc7000/dmr_glue.o | DMR |
| 5 | 2,160 | .ram_lo | `dmrDataRxPacket (+3)` | core/dmr/dmrData.o | DMR |
| 6 | 2,048 | .bss | `ring` | core/dmr/dmrAirQueue.o | DMR |
| 7 | 1,076 | .bss | `s` | core/dmr/call/dmr_call.o | DMR |
| 8 | 1,024 | .bss | `rx_buf` | platform/hrc7000/uart.o | HostLink |
| 9 | 672 | .bss | `inbox` | core/radio/radio_m17.o | M17 |
| 10 | 628 | .bss | `hostlink_view` | core/hostlink/hostlink_view.o | HostLink |
| 11 | 628 | .bss | `view` | core/m17link/m17link_rf.o | M17 |
| 12 | 512 | .bss | `lq` | m17link_apps/m17l_rf_glue.o | Messenger |
| 13 | 480 | .bss | `evq` | core/dmr/call/dmr_call.o | DMR |
| 14 | 408 | .bss | `rxq` | core/dmr/ambe/ambeVoice.o | DMR |
| 15 | 320 | .bss | `scaled.1` | core/dmr/ambe/ambeVoice.o | DMR |
| 16 | 320 | .bss | `ts.1` | m17link_apps/m17l_rf_glue.o | Messenger |
| 17 | 288 | .bss | `stats` | core/dmr/dmrDataService.o | DMR |
| 18 | 236 | .bss | `qsync` | m17link_apps/m17l_rf_glue.o | Messenger |
| 19 | 220 | .bss | `qsync_out` | m17link_apps/m17l_rf_glue.o | Messenger |
| 20 | 212 | .bss | `mailbox` | core/dmr/dmrDataService.o | DMR |
| 21 | 204 | .bss | `s` | core/cps/cps_fast.o | HostLink |
| 22 | 176 | .bss | `inbox_message` | core/ui/ui_svc_data.o | Messenger |
| 23 | 176 | .bss | `sms` | core/dmr/dmrDataService.o | DMR |
| 24 | 172 | .ramfunc | `set_div.constprop.0 (+2)` | platform/hrc7000/uart.o | HostLink |
| 25 | 160 | .bss | `stats` | core/dmr/call/dmr_call.o | DMR |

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
| 1 | 3,444 | .ram_lo | `conns` | core/net/tcp.o | Networking |
| 2 | 2,160 | .ram_lo | `dmrDataRxPacket (+3)` | core/dmr/dmrData.o | DMR |
| 3 | 1,896 | .ram_lo | `up (+1)` | core/hostlink/hostlink_net.o | Networking |
| 4 | 1,536 | .bss | `buf` | core/net/http.o | Networking |
| 5 | 1,080 | .bss | `hc` | core/net/http.o | Networking |
| 6 | 640 | .bss | `json` | core/net/webctl.o | Networking |
| 7 | 600 | .ram_lo | `tx` | core/dmr/ipGateway.o | Networking |
| 8 | 548 | .bss | `out` | core/snmp/snmp_agent.o | Networking |
| 9 | 536 | .bss | `out` | core/net/rigctld.o | Networking |
| 10 | 420 | .bss | `events` | core/snmp/snmp_agent.o | Networking |
| 11 | 412 | .bss | `st` | core/snmp/snmp_agent.o | Networking |
| 12 | 324 | .bss | `rf_out` | core/snmp/snmp_agent.o | Networking |
| 13 | 268 | .bss | `rf_req` | core/snmp/snmp_agent.o | Networking |
| 14 | 256 | .bss | `data` | core/snmp/snmp_agent.o | Networking |
| 15 | 201 | .bss | `rc` | core/net/rigctld.o | Networking |
| 16 | 196 | .data | `w` | core/net/webctl.o | Networking |
| 17 | 184 | .ramfunc | `chip_rx_restart` | drivers/modem/hrc7000/hrc7000_dmr.o | Hardware drivers |
| 18 | 176 | .bss | `msg` | core/snmp/snmp_agent.o | Networking |
| 19 | 160 | .bss | `r.0` | core/net/webctl.o | Networking |
| 20 | 148 | .ram_lo | `packet_rx_snap (+3)` | core/radio/radio_m17.o | M17 |
| 21 | 144 | .bss | `udpReq` | core/dmr/dmrDataService.o | DMR |
| 22 | 140 | .bss | `ipx` | core/dmr/dmrDataService.o | DMR |
| 23 | 88 | .bss | `ctx` | core/snmp/snmp_agent.o | Networking |
| 24 | 84 | .bss | `last_mcast` | core/net/mdns.o | Networking |
| 25 | 76 | .bss | `counts` | core/snmp/snmp_agent.o | Networking |

## UI work areas (RAM)

| # | Bytes | Section | Symbol | Object | Subsystem |
|---:|---:|---|---|---|---|
| 1 | 34,100 | .bss | `fb_words` | core/ui/gfx.o | UI |
| 2 | 1,280 | .bss | `row_hash` | core/ui/gfx.o | UI |
| 3 | 832 | .bss | `ui_st` | core/ui/ui_app.o | UI |
| 4 | 764 | .bss | `t.22` | core/ui/ui_menus.o | UI |
| 5 | 628 | .bss | `shared_view` | core/radio/radio_task.o | Radio core |
| 6 | 628 | .bss | `view` | core/ui/ui.o | UI |
| 7 | 628 | .bss | `mixed.5` | core/ui/ui_dual.o | UI |
| 8 | 628 | .bss | `ui_svc_view` | core/ui/ui_svc_storage.o | UI |
| 9 | 628 | .bss | `hostlink_view` | core/hostlink/hostlink_view.o | HostLink |
| 10 | 628 | .bss | `view` | core/m17link/m17link_rf.o | M17 |
| 11 | 480 | .bss | `recent` | core/ui/ui_app.o | UI |
| 12 | 434 | .bss | `w` | core/ui/m17h_text.o | Hebrew |
| 13 | 432 | .bss | `picks` | core/ui/ui_menus.o | UI |
| 14 | 420 | .bss | `engine` | core/input/input_task.o | UI |
| 15 | 412 | .bss | `st.5` | core/ui/ui_svc_radio.o | UI |
| 16 | 400 | .bss | `zq` | core/ui/ui_svc_storage.o | UI |
| 17 | 400 | .bss | `body_text` | core/m17link/m17link_ui.o | UI |
| 18 | 360 | .bss | `t.52` | core/ui/ui_menus.o | UI |
| 19 | 360 | .bss | `key_label` | core/ui/ui_menus.o | UI |
| 20 | 344 | .data | `settings` | core/ui/ui_svc_stub.o | UI |
| 21 | 288 | .bss | `events` | core/ui/ui_app.o | UI |
| 22 | 288 | .bss | `snap` | core/ui/ui_dual.o | UI |
| 23 | 256 | .bss | `filter_idx` | core/ui/ui_app.o | UI |
| 24 | 220 | .bss | `t.54` | core/ui/ui_menus.o | UI |
| 25 | 207 | .bss | `message_buffer` | core/ui/ui_menus.o | UI |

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
