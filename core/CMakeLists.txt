# SPDX-License-Identifier: MIT
set(M17LINK_CORE_SOURCES
  src/m17_basic.c
  src/m17_fec.c
  src/m17_frames.c
  src/m17_packet.c
  src/m17_rx.c
  src/m17_tx.c
  src/m17_iq.c
  src/m17_voice.c
)
add_library(m17link_core_static STATIC ${M17LINK_CORE_SOURCES})
add_library(m17link_core SHARED ${M17LINK_CORE_SOURCES} ${PROJECT_SOURCE_DIR}/host/kiss/src/kiss.c)
foreach(t m17link_core_static m17link_core)
  target_include_directories(${t} PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include ${PROJECT_SOURCE_DIR}/host/kiss/include)
  if(NOT MSVC)
    target_link_libraries(${t} PUBLIC m ${CMAKE_DL_LIBS})
  endif()
  set_target_properties(${t} PROPERTIES POSITION_INDEPENDENT_CODE ON)
endforeach()
set_target_properties(m17link_core PROPERTIES OUTPUT_NAME m17link VERSION ${PROJECT_VERSION} SOVERSION 0)
