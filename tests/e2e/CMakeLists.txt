# End-to-end voice+data test (SIMULATION): the firmware's application service, Codec 2 1600, M17 modulation and IQ,
# an independent receiver (tools/e2e/indep_rx.py + SP5WWP's decoders). The test runs when SP5WWP's tools are built
# (tools/e2e/build_sp5wwp.sh) and named by -DM17LINK_SP5WWP=<dir>/M17_Implementations/SP5WWP; libcodec2 is loaded at
# run time (exit 77 = skipped without it).
set(M17L_APPS ${PROJECT_SOURCE_DIR}/firmware/apps)
add_executable(m17l_e2e m17l_e2e.c ${M17L_APPS}/m17l_vd.c ${M17L_APPS}/m17l_msgr.c ${M17L_APPS}/m17l_store.c
  ${M17L_APPS}/m17l_lt.c ${M17L_APPS}/m17l_apps.c)
target_include_directories(m17l_e2e PRIVATE ${M17L_APPS})
target_link_libraries(m17l_e2e PRIVATE m17link_core_static m ${CMAKE_DL_LIBS})
set(M17LINK_SP5WWP "" CACHE PATH "SP5WWP tools directory for the end-to-end test")
if(M17LINK_SP5WWP)
  find_package(Python3 COMPONENTS Interpreter REQUIRED)
  add_test(NAME m17l_e2e COMMAND m17l_e2e --work ${CMAKE_CURRENT_BINARY_DIR} --json ${CMAKE_CURRENT_BINARY_DIR}/e2e.json
    --rx "${Python3_EXECUTABLE} ${PROJECT_SOURCE_DIR}/tools/e2e/indep_rx.py --sp5wwp ${M17LINK_SP5WWP}")
  set_tests_properties(m17l_e2e PROPERTIES SKIP_RETURN_CODE 77 TIMEOUT 600)
endif()
