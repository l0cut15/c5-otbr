# The following lines of boilerplate have to be in your project's CMakeLists
# in this exact order for cmake to work correctly
cmake_minimum_required(VERSION 3.5)

include($ENV{IDF_PATH}/tools/cmake/project.cmake)

# CONFIG_APP_REPRODUCIBLE_BUILD maps ESP-IDF and br/ paths. esp-thread-br is outside br/, so map the repository
# root too: the image then contains no build-host paths.
get_filename_component(C5_REPO_ROOT "${CMAKE_CURRENT_LIST_DIR}/.." ABSOLUTE)
idf_build_set_property(COMPILE_OPTIONS "-fmacro-prefix-map=${C5_REPO_ROOT}=/REPO" APPEND)
idf_build_set_property(COMPILE_OPTIONS "-fdebug-prefix-map=${C5_REPO_ROOT}=/REPO" APPEND)
project(c5_otbr)
