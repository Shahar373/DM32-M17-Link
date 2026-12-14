# SPDX-License-Identifier: MIT
# m17l_vd.c: the firmware's own VD codec (portable C, MIT), so OnAir shows M17Link VD text exactly as the DM32 does
add_library(m17link_onair MODULE src/m17link_onair.c ${PROJECT_SOURCE_DIR}/firmware/apps/m17l_vd.c)
target_include_directories(m17link_onair PRIVATE ${CMAKE_CURRENT_SOURCE_DIR}/sdk ${PROJECT_SOURCE_DIR}/firmware/apps)
target_link_libraries(m17link_onair PRIVATE m17link_core_static)
set_target_properties(m17link_onair PROPERTIES OUTPUT_NAME m17link-m17 PREFIX "" C_VISIBILITY_PRESET hidden)
# export only onair_plugin_entry: keep M17Link Core's symbols private inside the host process
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang" AND NOT APPLE AND NOT WIN32)
  target_link_options(m17link_onair PRIVATE -Wl,--exclude-libs,ALL)
endif()
