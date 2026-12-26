add_executable(test_core test_core.c)
target_link_libraries(test_core PRIVATE m17link_core_static)
add_test(NAME core_unit COMMAND test_core)
add_executable(test_kiss test_kiss.c)
target_link_libraries(test_kiss PRIVATE m17link_kiss)
add_test(NAME kiss_unit COMMAND test_kiss)
add_executable(test_tnc test_tnc.c ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17_tnc.c)
target_include_directories(test_tnc PRIVATE ${PROJECT_SOURCE_DIR}/firmware/host_interface)
target_link_libraries(test_tnc PRIVATE m17link_kiss)
add_test(NAME tnc_unit COMMAND test_tnc)
if(TARGET m17link_onair AND NOT WIN32)
  add_executable(test_onair_host test_onair_host.c ${PROJECT_SOURCE_DIR}/firmware/apps/m17l_vd.c)
  target_include_directories(test_onair_host PRIVATE ${PROJECT_SOURCE_DIR}/plugins/onair/sdk
                             ${PROJECT_SOURCE_DIR}/firmware/apps)
  target_link_libraries(test_onair_host PRIVATE m17link_core_static ${CMAKE_DL_LIBS})
  add_dependencies(test_onair_host m17link_onair)
  add_test(NAME onair_plugin_abi COMMAND test_onair_host $<TARGET_FILE:m17link_onair>)
  if(EXISTS ${PROJECT_SOURCE_DIR}/build/codec2/install/lib/libcodec2.so)
    set_tests_properties(onair_plugin_abi PROPERTIES
      ENVIRONMENT "M17LINK_CODEC2=${PROJECT_SOURCE_DIR}/build/codec2/install/lib/libcodec2.so")
  endif()
endif()
add_executable(test_m17link_port test_m17link_port.c ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17link_port.c
  ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17_tnc.c)
target_include_directories(test_m17link_port PRIVATE ${PROJECT_SOURCE_DIR}/firmware/host_interface)
target_link_libraries(test_m17link_port PRIVATE m17link_kiss)
add_test(NAME m17link_port_unit COMMAND test_m17link_port)
# The same with CONFIG_M17LINK_RELIABLE: GET_INFO claims capability bit 12 (KISS_INTERFACE.md 2.6)
add_executable(test_m17link_port_reliable test_m17link_port.c ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17link_port.c
  ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17_tnc.c)
target_include_directories(test_m17link_port_reliable PRIVATE ${PROJECT_SOURCE_DIR}/firmware/host_interface)
target_link_libraries(test_m17link_port_reliable PRIVATE m17link_kiss)
target_compile_definitions(test_m17link_port_reliable PRIVATE M17L_RELIABLE=1)
add_test(NAME m17link_port_reliable_unit COMMAND test_m17link_port_reliable)
# Device roles (experimental, docs/post-rc1/DEVICE_ROLES.md)
add_executable(test_m17link_role test_m17link_role.c ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17link_port.c
  ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17link_role.c ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17_tnc.c)
target_include_directories(test_m17link_role PRIVATE ${PROJECT_SOURCE_DIR}/firmware/host_interface)
target_link_libraries(test_m17link_role PRIVATE m17link_kiss)
add_test(NAME m17link_role_unit COMMAND test_m17link_role)
set(M17L_APPS ${PROJECT_SOURCE_DIR}/firmware/apps)
set(M17L_APPS_SRC_LIB ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_msgr.c ${M17L_APPS}/m17l_quick.c ${M17L_APPS}/m17l_qsync.c ${M17L_APPS}/m17l_lq.c
  ${M17L_APPS}/m17l_store.c ${M17L_APPS}/m17l_log.c ${M17L_APPS}/m17l_lt.c ${M17L_APPS}/m17l_scope.c ${M17L_APPS}/m17l_apps.c ${M17L_APPS}/m17l_aplmin.c)
set(M17L_APPS_SRC test_m17l_apps.c ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_msgr.c ${M17L_APPS}/m17l_quick.c ${M17L_APPS}/m17l_qsync.c ${M17L_APPS}/m17l_lq.c
  ${M17L_APPS}/m17l_store.c ${M17L_APPS}/m17l_log.c ${M17L_APPS}/m17l_lt.c ${M17L_APPS}/m17l_scope.c ${M17L_APPS}/m17l_apps.c)
add_executable(test_m17l_apps ${M17L_APPS_SRC})
target_include_directories(test_m17l_apps PRIVATE ${M17L_APPS})
add_test(NAME m17l_apps_unit COMMAND test_m17l_apps)
# The same tests with the experimental long-message store (CONFIG_M17LINK_MSG_LONG): 160-byte texts, 12 x 48 quick
add_executable(test_m17l_apps_long ${M17L_APPS_SRC})
target_include_directories(test_m17l_apps_long PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_apps_long PRIVATE M17L_MSGR_TEXT=160u M17L_MSGR_QUICK=12u M17L_MSGR_QUICK_LEN=48u)
add_test(NAME m17l_apps_long_unit COMMAND test_m17l_apps_long)
# Voice message store (Phase 11.8 prototype, docs/phase11/STANDALONE_VOICE_MESSAGES.md): host and simulator only
add_executable(test_m17l_vmsg test_m17l_vmsg.c ${M17L_APPS}/m17l_vmsg.c)
target_include_directories(test_m17l_vmsg PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_vmsg PRIVATE M17L_VMSG_PROTOTYPE=1)
add_test(NAME m17l_vmsg_unit COMMAND test_m17l_vmsg)
# Settings record (docs/phase11/SETTINGS_PERSISTENCE.md, kept by FP2.1 images): on the RAM flash model
add_executable(test_m17l_settings test_m17l_settings.c ${M17L_APPS}/m17l_settings.c ${M17L_APPS}/m17l_store.c ${M17L_APPS}/m17l_rcfg.c
  ${M17L_APPS}/m17l_log.c ${M17L_APPS}/m17l_msgr.c ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_quick.c ${M17L_APPS}/m17l_lt.c)
target_include_directories(test_m17l_settings PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_settings PRIVATE M17L_SETTINGS_PROTOTYPE=1)
add_test(NAME m17l_settings_unit COMMAND test_m17l_settings)
# The same, with the FP3 repeat policy in the record
add_executable(test_m17l_settings_fp3 test_m17l_settings.c ${M17L_APPS}/m17l_settings.c ${M17L_APPS}/m17l_store.c ${M17L_APPS}/m17l_rcfg.c
  ${M17L_APPS}/m17l_log.c ${M17L_APPS}/m17l_msgr.c ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_quick.c ${M17L_APPS}/m17l_lt.c)
target_include_directories(test_m17l_settings_fp3 PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_settings_fp3 PRIVATE M17L_SETTINGS_PROTOTYPE=1 M17L_RELIABLE=1 M17L_HD_TX=1)
add_test(NAME m17l_settings_fp3_unit COMMAND test_m17l_settings_fp3)
add_executable(gen_m17l_vectors gen_m17l_vectors.c ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_lt.c)
target_include_directories(gen_m17l_vectors PRIVATE ${M17L_APPS})
add_test(NAME m17l_vd_vectors COMMAND ${CMAKE_COMMAND} -DGEN=$<TARGET_FILE:gen_m17l_vectors>
  -DREF=${PROJECT_SOURCE_DIR}/tests/vectors/m17l_vd_vectors.json -P ${CMAKE_CURRENT_SOURCE_DIR}/compare_output.cmake)
# Radio UI (Session 3): the Hebrew text layer of the DM32 screen, plus the --visual filter the Python differential
# test drives (tests/sdk/test_m17h_diff.py)
add_executable(test_m17h_text test_m17h_text.c ${PROJECT_SOURCE_DIR}/firmware/rf_tree/core/ui/m17h_text.c)
target_include_directories(test_m17h_text PRIVATE ${PROJECT_SOURCE_DIR}/firmware/rf_tree/core/ui)
add_test(NAME m17h_text_unit COMMAND test_m17h_text)
# Multi-tap Hebrew input: the brief's sentences typed key by key (docs/development/KEYPAD_INPUT_TESTS.md)
add_executable(test_m17h_input test_m17h_input.c ${PROJECT_SOURCE_DIR}/firmware/rf_tree/core/ui/m17h_input.c
	${PROJECT_SOURCE_DIR}/firmware/rf_tree/core/ui/m17h_text.c)
target_include_directories(test_m17h_input PRIVATE ${PROJECT_SOURCE_DIR}/firmware/rf_tree/core/ui)
add_test(NAME m17h_input_unit COMMAND test_m17h_input)

# Serialized GET_INFO/GET_STATUS answers of the firmware TNC for hosts (Session 1): the committed file must match
add_executable(gen_tnc_fixtures gen_tnc_fixtures.c ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17_tnc.c)
target_include_directories(gen_tnc_fixtures PRIVATE ${PROJECT_SOURCE_DIR}/firmware/host_interface)
target_link_libraries(gen_tnc_fixtures PRIVATE m17link_kiss)
add_test(NAME tnc_status_fixtures COMMAND ${CMAKE_COMMAND} -DGEN=$<TARGET_FILE:gen_tnc_fixtures>
  -DREF=${PROJECT_SOURCE_DIR}/tests/fixtures/tnc_status_fixtures.json -P ${CMAKE_CURRENT_SOURCE_DIR}/compare_output.cmake)
# Phase 16: location fixes (coordinate text, sharing off after restart) as the firmware builds them, and location
# format B (M17L_VD_LOC_V2, host and simulation only)
set(M17L_LOC_SRC test_m17l_location.c ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_msgr.c ${M17L_APPS}/m17l_quick.c ${M17L_APPS}/m17l_lq.c)
add_executable(test_m17l_location ${M17L_LOC_SRC})
target_include_directories(test_m17l_location PRIVATE ${M17L_APPS})
add_test(NAME m17l_location_unit COMMAND test_m17l_location)
add_executable(test_m17l_location_v2 ${M17L_LOC_SRC})
target_include_directories(test_m17l_location_v2 PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_location_v2 PRIVATE M17L_VD_LOC_V2=1)
add_test(NAME m17l_location_v2_unit COMMAND test_m17l_location_v2)
# Automatic position reports (post-RC1 proposal, docs/post-rc1/HANDHELD_GPS_REPORTING.md): a pure decision function, host only
add_executable(test_m17l_posrep test_m17l_posrep.c ${PROJECT_SOURCE_DIR}/firmware/apps/m17l_posrep.c)
target_include_directories(test_m17l_posrep PRIVATE ${PROJECT_SOURCE_DIR}/firmware/apps)
add_test(NAME m17l_posrep_unit COMMAND test_m17l_posrep)

# Automatic position reports bound into the apps service (CONFIG_M17LINK_POSREP, post-RC1)
add_executable(test_m17l_apps_posrep test_m17l_apps_posrep.c ${M17L_APPS_SRC_LIB} ${M17L_APPS}/m17l_posrep.c)
target_include_directories(test_m17l_apps_posrep PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_apps_posrep PRIVATE M17L_APPS_POSREP=1)
add_test(NAME m17l_apps_posrep_unit COMMAND test_m17l_apps_posrep)

# Reliable addressed messaging (CONFIG_M17LINK_RELIABLE, post-RC1, docs/protocol/RELIABLE_MESSAGING.md): two messengers on a
# lossy half-duplex air with one packet slot per radio, a busy channel and a clock. SIMULATION
add_executable(test_m17l_reliable test_m17l_reliable.c ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_msgr.c ${M17L_APPS}/m17l_quick.c ${M17L_APPS}/m17l_lq.c)
target_include_directories(test_m17l_reliable PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_reliable PRIVATE M17L_RELIABLE=1)
add_test(NAME m17l_reliable_unit COMMAND test_m17l_reliable)
# The same scenarios and the FP3 repeat policy
add_executable(test_m17l_reliable_fp3 test_m17l_reliable.c ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_msgr.c ${M17L_APPS}/m17l_quick.c ${M17L_APPS}/m17l_lq.c)
target_include_directories(test_m17l_reliable_fp3 PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_reliable_fp3 PRIVATE M17L_RELIABLE=1 M17L_HD_TX=1)
add_test(NAME m17l_reliable_fp3_unit COMMAND test_m17l_reliable_fp3)
# ... and FP3.1's receipts, which belong to who owns them when they go out
add_executable(test_m17l_reliable_fp31 test_m17l_reliable.c ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_msgr.c ${M17L_APPS}/m17l_quick.c ${M17L_APPS}/m17l_lq.c)
target_include_directories(test_m17l_reliable_fp31 PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_reliable_fp31 PRIVATE M17L_RELIABLE=1 M17L_HD_TX=1 M17L_RCPT_OWNER=1)
add_test(NAME m17l_reliable_fp31_unit COMMAND test_m17l_reliable_fp31)

add_executable(test_m17l_apps_reliable test_m17l_apps_reliable.c ${M17L_APPS_SRC_LIB} ${M17L_APPS}/m17l_posrep.c)
target_include_directories(test_m17l_apps_reliable PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_apps_reliable PRIVATE M17L_APPS_POSREP=1 M17L_RELIABLE=1)
add_test(NAME m17l_apps_reliable_unit COMMAND test_m17l_apps_reliable)
# RC2.1 (overlay 1690, docs/rc2-1/RECEPTION_METADATA.md): each received message keeps the level measured with its own
# packet (never a later or earlier one), duplicates and reloads add none, and a receipt records its latency
add_executable(test_m17l_apps_rc21 test_m17l_apps_rc21.c ${M17L_APPS_SRC_LIB})
target_include_directories(test_m17l_apps_rc21 PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_apps_rc21 PRIVATE M17L_RELIABLE=1 M17L_RC21=1)
add_test(NAME m17l_apps_rc21_unit COMMAND test_m17l_apps_rc21)

# The DATA ONLY receiver (CONFIG_M17LINK_DATAONLY, post-RC1, docs/post-rc1/APL_FIRMWARE_POLICY.md): the module alone, with no retention
# (APP_LAYER.md) and with the experimental 120 s policy, then inside the apps layer next to reliable messaging. SIMULATION
add_executable(test_m17l_aplmin test_m17l_aplmin.c ${M17L_APPS}/m17l_aplmin.c)
target_include_directories(test_m17l_aplmin PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_aplmin PRIVATE M17L_DATAONLY=1)
add_test(NAME m17l_aplmin_unit COMMAND test_m17l_aplmin)
add_executable(test_m17l_aplmin_retain test_m17l_aplmin.c ${M17L_APPS}/m17l_aplmin.c)
target_include_directories(test_m17l_aplmin_retain PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_aplmin_retain PRIVATE M17L_DATAONLY=1 APLM_SEEN_RETAIN_MS=120000u)
add_test(NAME m17l_aplmin_retain_unit COMMAND test_m17l_aplmin_retain)
add_executable(test_m17l_apps_dataonly test_m17l_apps_dataonly.c ${M17L_APPS_SRC_LIB} ${M17L_APPS}/m17l_posrep.c)
target_include_directories(test_m17l_apps_dataonly PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_apps_dataonly PRIVATE M17L_DATAONLY=1 M17L_RELIABLE=1 M17L_APPS_POSREP=1 APLM_SEEN_RETAIN_MS=120000u)
add_test(NAME m17l_apps_dataonly_unit COMMAND test_m17l_apps_dataonly)

# RC2.3 Phase A (EXPERIMENTAL, not in any firmware profile): Location D1 / device telemetry DT1 codecs, the RAM-only
# reporting configuration and the reporting policy state machine. HOST only.
add_executable(test_m17l_d1_dt1 test_m17l_d1_dt1.c ${PROJECT_SOURCE_DIR}/firmware/apps/m17l_d1.c
               ${PROJECT_SOURCE_DIR}/firmware/apps/m17l_dt1.c ${PROJECT_SOURCE_DIR}/firmware/apps/m17l_rcfg.c)
target_include_directories(test_m17l_d1_dt1 PRIVATE ${PROJECT_SOURCE_DIR}/firmware/apps)
add_test(NAME m17l_d1_dt1_unit COMMAND test_m17l_d1_dt1)
add_executable(test_m17l_rpol test_m17l_rpol.c ${PROJECT_SOURCE_DIR}/firmware/apps/m17l_rpol.c
               ${PROJECT_SOURCE_DIR}/firmware/apps/m17l_rcfg.c)
target_include_directories(test_m17l_rpol PRIVATE ${PROJECT_SOURCE_DIR}/firmware/apps)
add_test(NAME m17l_rpol_unit COMMAND test_m17l_rpol)
# RC2.3 Phase B (EXPERIMENTAL, CONFIG_M17LINK_RC23, profile m17link-rc23-telemetry): data-source adapters, the D1 / DT1
# receiver, the reporting policy in dry run and their binding into the apps service. HOST / SIMULATION only.
set(M17L_RC23_SRC ${M17L_APPS}/m17l_d1.c ${M17L_APPS}/m17l_dt1.c ${M17L_APPS}/m17l_rcfg.c ${M17L_APPS}/m17l_rpol.c
    ${M17L_APPS}/m17l_rsrc.c ${M17L_APPS}/m17l_rtel.c ${M17L_APPS}/m17l_rdry.c)
add_executable(test_m17l_rc23 test_m17l_rc23.c ${M17L_APPS_SRC_LIB} ${M17L_APPS}/m17l_posrep.c ${M17L_RC23_SRC})
target_include_directories(test_m17l_rc23 PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_rc23 PRIVATE M17L_RC23=1 M17L_D1=1 M17L_DT1=1 M17L_APPS_POSREP=1 M17L_RELIABLE=1)
add_test(NAME m17l_rc23_unit COMMAND test_m17l_rc23)
# RC2.3 Phase C2: the transmit stage on a simulated radio, with a 6-hour endurance run (docs/rc2-3/PHASE_C2.md)
add_executable(test_m17l_rtx test_m17l_rtx.c ${M17L_APPS_SRC_LIB} ${M17L_APPS}/m17l_posrep.c ${M17L_RC23_SRC}
               ${M17L_APPS}/m17l_rtx.c)
target_include_directories(test_m17l_rtx PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_rtx PRIVATE M17L_RTX_DIAG=1 M17L_RC23=1 M17L_RC23_TX=1 M17L_D1=1 M17L_DT1=1 M17L_APPS_POSREP=1
                           M17L_RELIABLE=1 M17L_DATAONLY=1)
if(NOT MSVC)
  target_link_libraries(test_m17l_rtx PRIVATE m)
endif()
add_test(NAME m17l_rtx_unit COMMAND test_m17l_rtx)
# Field Preview 2 stabilisation (docs/rc2-3/FP2_FIRMWARE_FIXES.md): the same switches, scenarios of F-01..F-04, F-06, F-11
add_executable(test_m17l_fp2 test_m17l_fp2.c ${M17L_APPS_SRC_LIB} ${M17L_APPS}/m17l_posrep.c ${M17L_RC23_SRC}
               ${M17L_APPS}/m17l_rtx.c)
target_include_directories(test_m17l_fp2 PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_fp2 PRIVATE M17L_RC23=1 M17L_RC23_TX=1 M17L_D1=1 M17L_DT1=1 M17L_APPS_POSREP=1
                           M17L_RELIABLE=1 M17L_DATAONLY=1 M17L_RC21=1)
add_test(NAME m17l_fp2_unit COMMAND test_m17l_fp2)
# RC2.3 Phase C4: GWS1 Gateway status decoder and receive (docs/rc2-3/PHASE_C4.md); with and without the switch
foreach(gws IN ITEMS 1 0)
  add_executable(test_m17l_gws1_${gws} test_m17l_gws1.c ${M17L_APPS}/m17l_gws1.c ${M17L_APPS}/m17l_rtel.c
                 ${M17L_APPS}/m17l_d1.c ${M17L_APPS}/m17l_dt1.c ${M17L_APPS}/m17l_vd.c)
  target_include_directories(test_m17l_gws1_${gws} PRIVATE ${M17L_APPS} ${CMAKE_CURRENT_SOURCE_DIR})
  target_compile_definitions(test_m17l_gws1_${gws} PRIVATE M17L_RC23=1 M17L_D1=1 M17L_DT1=1 M17L_RC23_GWS1=${gws} M17L_GWS1_CODEC=1)
  add_test(NAME m17l_gws1_${gws}_unit COMMAND test_m17l_gws1_${gws})
endforeach()
# RC2.3 Phase C1: integer distance and bearing for the Peer page (docs/rc2-3/PHASE_C1.md)
add_executable(test_m17l_geo test_m17l_geo.c ${M17L_APPS}/m17l_geo.c)
target_include_directories(test_m17l_geo PRIVATE ${M17L_APPS})
if(NOT MSVC)
  target_link_libraries(test_m17l_geo PRIVATE m)
endif()
add_test(NAME m17l_geo_unit COMMAND test_m17l_geo)
# FP3 resource study (overlay 2000, docs/fp3/RESOURCE_STUDY.md): the small snprintf and strstr against the host's own
add_executable(test_m17link_libc test_m17link_libc.c ${PROJECT_SOURCE_DIR}/firmware/rf_tree/core/m17link/m17link_libc.c)
target_compile_definitions(test_m17link_libc PRIVATE M17LINK_LIBC_HOST_TEST)
add_test(NAME m17link_libc_unit COMMAND test_m17link_libc)
# FP3 HD laboratory (docs/fp3/HD_LAB.md): KISS port 3 in the firmware's host port, and HD DATA objects in the messenger
add_executable(test_m17link_hdraw test_m17link_hdraw.c ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17link_port.c
  ${PROJECT_SOURCE_DIR}/firmware/host_interface/m17_tnc.c)
target_include_directories(test_m17link_hdraw PRIVATE ${PROJECT_SOURCE_DIR}/firmware/host_interface)
target_link_libraries(test_m17link_hdraw PRIVATE m17link_kiss)
add_test(NAME m17link_hdraw_unit COMMAND test_m17link_hdraw)
add_executable(test_m17l_apps_hd test_m17l_apps_hd.c ${M17L_APPS_SRC_LIB} ${M17L_APPS}/m17l_posrep.c ${M17L_RC23_SRC})
target_include_directories(test_m17l_apps_hd PRIVATE ${M17L_APPS})
target_compile_definitions(test_m17l_apps_hd PRIVATE M17L_HD=1 M17L_RC21=1 M17L_RC23=1 M17L_D1=1 M17L_DT1=1 M17L_APPS_POSREP=1 M17L_RELIABLE=1)
add_test(NAME m17l_apps_hd_unit COMMAND test_m17l_apps_hd)
