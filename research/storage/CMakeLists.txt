# SPDX-License-Identifier: MIT
# Phase 18A storage research: a standalone build (not part of the root CMakeLists.txt; not linked into firmware).
#   cmake -S research/storage -B build-storage [-DM17S_SANITIZE=ON] && cmake --build build-storage
#   ctest --test-dir build-storage
cmake_minimum_required(VERSION 3.16)
project(m17s_research C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
option(M17S_SANITIZE "Build with AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
set(M17S_HOST_MAX_SECTORS 1024 CACHE STRING "M17S_MAX_SECTORS for host builds (4 MiB at 4 KiB sectors)")

enable_testing()
set(LIB ${CMAKE_CURRENT_SOURCE_DIR}/lib)
set(TST ${CMAKE_CURRENT_SOURCE_DIR}/../../tests/storage/c)

# Phase 25.1: GCC/Clang flags only where the compiler takes them (MinGW-w64 on Windows is the supported Windows
# toolchain for the endurance launcher; MSVC is NOT VERIFIED)
if(NOT MSVC)
  add_compile_options(-Wall -Wextra -Wshadow)
endif()
if(M17S_SANITIZE)
  add_compile_options(-fsanitize=address,undefined -fno-omit-frame-pointer -g)
  add_link_options(-fsanitize=address,undefined)
endif()

add_library(m17s STATIC ${LIB}/m17s.c ${LIB}/m17s_model.c)
target_include_directories(m17s PUBLIC ${LIB})
target_compile_definitions(m17s PUBLIC M17S_MAX_SECTORS=${M17S_HOST_MAX_SECTORS})
if(NOT MSVC)
  target_compile_options(m17s PRIVATE -Wconversion)
endif()

add_library(m17s_sim STATIC ${LIB}/m17s_sim.c)
target_link_libraries(m17s_sim PUBLIC m17s)

# libm where the platform has one (not MSVC)
set(M17S_LIBM m)
if(MSVC)
  set(M17S_LIBM "")
endif()

# Phase 18B: the application storage contract m17a@1.x (1.1 since Phase 25.1) (research/storage/integration)
set(INTEG ${CMAKE_CURRENT_SOURCE_DIR}/integration)
add_library(m17a STATIC ${INTEG}/m17a.c)
target_include_directories(m17a PUBLIC ${INTEG})
target_link_libraries(m17a PUBLIC m17s)
if(NOT MSVC)
  target_compile_options(m17a PRIVATE -Wconversion)
endif()

foreach(t test_m17s_basic test_m17s_model test_m17a)
  add_executable(${t} ${TST}/${t}.c)
  target_link_libraries(${t} m17s_sim m17a)
  add_test(NAME ${t} COMMAND ${t})
endforeach()

add_executable(m17s_campaign ${TST}/m17s_campaign.c)
target_link_libraries(m17s_campaign m17s_sim ${M17S_LIBM})
add_test(NAME m17s_scenarios COMMAND m17s_campaign scenarios)
add_test(NAME m17s_powercut_short COMMAND m17s_campaign powercut --count 300 --seed 7)
add_test(NAME m17s_restarts_short COMMAND m17s_campaign restarts --count 300 --seed 7)
add_test(NAME m17s_corrupt_short COMMAND m17s_campaign corrupt --count 100 --seed 7)
add_test(NAME m17s_ops_short COMMAND m17s_campaign ops --count 3000 --kib 64 --seed 7)

# Phase 18B campaigns (voice, endurance through m17a@1.0, malformed metadata, performance); short runs here
add_executable(m17b_campaign ${TST}/m17b_campaign.c)
target_link_libraries(m17b_campaign m17a m17s_sim ${M17S_LIBM})
add_test(NAME m17b_voice COMMAND m17b_campaign voice)
add_test(NAME m17b_endurance_short COMMAND m17b_campaign endurance --ops 1500 --restarts 30 --cuts 100 --kib 64 --seed 7)
add_test(NAME m17b_corrupt COMMAND m17b_campaign corrupt)
# regression: this seed stranded the store with no free sector after a power cut (fixed by move_head in m17s.c)
add_test(NAME m17b_endurance_regress_nofree COMMAND m17b_campaign endurance --ops 961 --restarts 0 --cuts 100 --kib 64 --seed 7 --pick legacy)
# regression: wear levelling chose a cold sector that fit nowhere while no sector was free (fixed in pick_victim)
add_test(NAME m17b_endurance_regress_wear COMMAND m17b_campaign endurance --ops 700 --restarts 0 --cuts 700 --kib 64 --seed 3 --pick legacy)

# Phase 18B.4: the messenger persistence simulator. It compiles the Phase 19A messenger sources READ-ONLY from
# firmware/apps (nothing there is changed) and serves their m17l_conv_store_t with M17P on synthetic flash.
set(FWAPPS ${CMAKE_CURRENT_SOURCE_DIR}/../../firmware/apps)
if(EXISTS ${FWAPPS}/m17l_conv.c)
  set(FWAPPS_SRC m17l_conv.c m17l_vd.c m17l_msgr.c m17l_quick.c m17l_qsync.c m17l_lq.c m17l_store.c m17l_log.c
      m17l_lt.c m17l_scope.c m17l_apps.c)
  list(TRANSFORM FWAPPS_SRC PREPEND ${FWAPPS}/)
  add_library(m17l_fwapps STATIC ${FWAPPS_SRC})
  target_include_directories(m17l_fwapps PUBLIC ${FWAPPS})
  target_compile_options(m17l_fwapps PRIVATE -w)   # their warnings are checked by tests/messenger-ui, not here
  add_executable(msgr_sim ${INTEG}/msgr_sim.c ${INTEG}/m17p_conv_store.c)
  target_link_libraries(msgr_sim m17a m17s_sim m17l_fwapps)
  add_test(NAME msgr_sim_quick COMMAND msgr_sim --quick --quiet)
  add_test(NAME test_m17p_conv_store COMMAND msgr_sim --kib 64 --quick --quiet --seed 3)
endif()

# Persistent settings: HOST-ONLY prototype of the 16-byte M17Link record in an RFKV sector (simulated; docs/post-rc1/PERSISTENT_SETTINGS_PROTOTYPE.md)
set(SETT ${CMAKE_CURRENT_SOURCE_DIR}/settings)
add_library(m17set STATIC ${SETT}/m17set.c ${SETT}/rfkv_sim.c)
target_include_directories(m17set PUBLIC ${SETT})
add_executable(test_m17set ${TST}/test_m17set.c)
target_link_libraries(test_m17set m17set)
add_test(NAME test_m17set COMMAND test_m17set)
