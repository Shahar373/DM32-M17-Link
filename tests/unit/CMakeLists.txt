add_executable(test_core test_core.c)
target_link_libraries(test_core PRIVATE m17link_core_static)
add_test(NAME core_unit COMMAND test_core)
