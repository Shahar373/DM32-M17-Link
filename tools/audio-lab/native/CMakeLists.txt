# SPDX-License-Identifier: MIT
# Phase 22A audio lab native helper. Host only; built locally, never distributed.
#   cmake -S . -B build -DAL_SRC=<research/codec2/_work> [-DAL_REF_LIB=<libcodec2.a> -DAL_REF_INC=<include dir>]
cmake_minimum_required(VERSION 3.13)
project(audiolab_native C)
set(CMAKE_C_STANDARD 99)
if(NOT AL_SRC)
  get_filename_component(AL_SRC "${CMAKE_CURRENT_SOURCE_DIR}/../../../research/codec2/_work" ABSOLUTE)
endif()
get_filename_component(AL_X1600 "${CMAKE_CURRENT_SOURCE_DIR}/../../../research/codec2/c2x1600" ABSOLUTE)
set(C2FX "${AL_SRC}/c2fx")
if(NOT EXISTS "${C2FX}/include/c2fx.h")
  message(FATAL_ERROR "c2fx sources not found at ${C2FX}; run research/codec2/fetch.sh first")
endif()
# The same source lists c2fx publishes (c2fx.mk): decoder, encoder, dsp.
set(C2FX_SRCS
  src/c2fx_version.c src/tables/c2_3200_tab.c src/dsp/c2fx_exp2_tab.c src/c2fx_frame.c src/c2fx_quant.c
  src/c2fx_lpc.c src/c2fx_envelope.c src/c2fx_phase.c src/c2fx_synth.c src/c2fx_lost.c src/c2fx_decode.c
  src/tables/c2fx_window.c src/c2fx_analysis.c src/c2fx_pitch.c src/c2fx_voicing.c src/c2fx_encode.c
  src/dsp/c2fx_fft.c src/dsp/c2fx_math.c src/dsp/c2fx_tables.c)
list(TRANSFORM C2FX_SRCS PREPEND "${C2FX}/")
set(CODEC_SRCS ${C2FX_SRCS} "${AL_X1600}/c2x1600.c" "${AL_X1600}/c2x1600_env.c")
set(CODEC_INC "${C2FX}/include" "${C2FX}/src" "${C2FX}/src/tables" "${C2FX}/src/dsp" "${AL_X1600}")

add_library(audiolab_native SHARED audiolab_native.c ${CODEC_SRCS})
target_include_directories(audiolab_native PRIVATE ${CODEC_INC})
set_target_properties(audiolab_native PROPERTIES C_VISIBILITY_PRESET hidden PREFIX "lib")
if(MSVC)
  target_compile_options(audiolab_native PRIVATE /O2)
else()
  target_compile_options(audiolab_native PRIVATE -O2 -Wall)
  target_link_libraries(audiolab_native PRIVATE m)
endif()
if(AL_REF_LIB AND AL_REF_INC)
  target_compile_definitions(audiolab_native PRIVATE AL_WITH_REF=1)
  target_include_directories(audiolab_native PRIVATE "${AL_REF_INC}")
  target_link_libraries(audiolab_native PRIVATE "${AL_REF_LIB}")
  if(NOT MSVC)
    target_link_libraries(audiolab_native PRIVATE m)
  endif()
endif()

if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  add_executable(al_bench al_bench.c audiolab_native.c ${CODEC_SRCS})
  target_include_directories(al_bench PRIVATE ${CODEC_INC})
  target_compile_options(al_bench PRIVATE -O2 -Wall)
  target_compile_definitions(al_bench PRIVATE AL_WRAP_MALLOC=1)
  target_link_options(al_bench PRIVATE -Wl,--wrap=malloc,--wrap=calloc,--wrap=free,--wrap=realloc)
  target_link_libraries(al_bench PRIVATE m pthread)
  if(AL_REF_LIB AND AL_REF_INC)
    target_compile_definitions(al_bench PRIVATE AL_WITH_REF=1)
    target_include_directories(al_bench PRIVATE "${AL_REF_INC}")
    target_link_libraries(al_bench PRIVATE "${AL_REF_LIB}" m)
  endif()
endif()

# Phase 22B: the local audio diagnostic candidate (adiag/m17l_adiag.c, switch M17L_AUDIO_DIAG) and its ctypes shim.
add_library(adiag_native SHARED adiag/adiag_host.c adiag/m17l_adiag.c ${CODEC_SRCS})
target_include_directories(adiag_native PRIVATE ${CODEC_INC} "${CMAKE_CURRENT_SOURCE_DIR}/adiag")
target_compile_definitions(adiag_native PRIVATE M17L_AUDIO_DIAG=1)
set_target_properties(adiag_native PROPERTIES C_VISIBILITY_PRESET hidden PREFIX "lib")
if(NOT MSVC)
  target_compile_options(adiag_native PRIVATE -O2 -Wall -Wextra)
  target_link_libraries(adiag_native PRIVATE m)
endif()
# Optional: RadioFoundry's own mic high-pass and limiter headers (core/dsp/hpf1.h, miclimit.h), to check the lab's
# Python ports bit for bit. Only when a RadioFoundry tree is given (-DAL_RF_TREE=..., e.g. firmware/_work/pr).
if(AL_RF_TREE AND EXISTS "${AL_RF_TREE}/core/dsp/miclimit.h")
  add_library(rfdsp_ref SHARED adiag/rfdsp_ref.c)
  target_include_directories(rfdsp_ref PRIVATE "${AL_RF_TREE}/core" "${AL_RF_TREE}/core/dsp")
  set_target_properties(rfdsp_ref PROPERTIES C_VISIBILITY_PRESET hidden PREFIX "lib")
endif()
