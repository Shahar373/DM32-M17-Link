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

add_compile_options(-Wall -Wextra -Wshadow)
if(M17S_SANITIZE)
  add_compile_options(-fsanitize=address,undefined -fno-omit-frame-pointer -g)
  add_link_options(-fsanitize=address,undefined)
endif()

add_library(m17s STATIC ${LIB}/m17s.c ${LIB}/m17s_model.c)
target_include_directories(m17s PUBLIC ${LIB})
target_compile_definitions(m17s PUBLIC M17S_MAX_SECTORS=${M17S_HOST_MAX_SECTORS})
target_compile_options(m17s PRIVATE -Wconversion)

add_library(m17s_sim STATIC ${LIB}/m17s_sim.c)
target_link_libraries(m17s_sim PUBLIC m17s)

# Phase 18B: the application storage contract m17a@1.0 (research/storage/integration)
set(INTEG ${CMAKE_CURRENT_SOURCE_DIR}/integration)
add_library(m17a STATIC ${INTEG}/m17a.c)
target_include_directories(m17a PUBLIC ${INTEG})
target_link_libraries(m17a PUBLIC m17s)
target_compile_options(m17a PRIVATE -Wconversion)

foreach(t test_m17s_basic test_m17s_model test_m17a)
  add_executable(${t} ${TST}/${t}.c)
  target_link_libraries(${t} m17s_sim m17a)
  add_test(NAME ${t} COMMAND ${t})
endforeach()

add_executable(m17s_campaign ${TST}/m17s_campaign.c)
target_link_libraries(m17s_campaign m17s_sim m)
add_test(NAME m17s_scenarios COMMAND m17s_campaign scenarios)
add_test(NAME m17s_powercut_short COMMAND m17s_campaign powercut --count 300 --seed 7)
add_test(NAME m17s_restarts_short COMMAND m17s_campaign restarts --count 300 --seed 7)
add_test(NAME m17s_corrupt_short COMMAND m17s_campaign corrupt --count 100 --seed 7)
add_test(NAME m17s_ops_short COMMAND m17s_campaign ops --count 3000 --kib 64 --seed 7)
