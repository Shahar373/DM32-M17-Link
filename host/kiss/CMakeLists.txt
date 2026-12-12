# SPDX-License-Identifier: MIT
add_library(m17link_kiss STATIC src/kiss.c)
target_include_directories(m17link_kiss PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
set_target_properties(m17link_kiss PROPERTIES POSITION_INDEPENDENT_CODE ON)
