cmake_minimum_required(VERSION 3.20)
project(skt_ime_native LANGUAGES CXX)

set(LIBRIME_SOURCE_DIR "" CACHE PATH "librime source directory")
set(LIBRIME_BUILD_DIR "" CACHE PATH "librime build directory")
if(NOT LIBRIME_SOURCE_DIR OR NOT LIBRIME_BUILD_DIR)
  message(FATAL_ERROR "LIBRIME_SOURCE_DIR and LIBRIME_BUILD_DIR are required")
endif()

find_library(RIME_LIBRARY NAMES rime librime
  PATHS "${LIBRIME_BUILD_DIR}/lib" "${LIBRIME_BUILD_DIR}/lib/Release"
  NO_DEFAULT_PATH)
if(NOT RIME_LIBRARY)
  message(FATAL_ERROR "librime library was not found under ${LIBRIME_BUILD_DIR}")
endif()

find_path(BOOST_INCLUDE_DIR boost/signals2/connection.hpp)
if(NOT BOOST_INCLUDE_DIR)
  message(FATAL_ERROR "Boost headers were not found")
endif()

add_library(skt_ime MODULE
  skt_personal_filter.cc
  commit_event_queue.cc
  commit_event_c_api.cc)
target_compile_features(skt_ime PRIVATE cxx_std_17)
target_include_directories(skt_ime PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}"
  "${LIBRIME_SOURCE_DIR}/src"
  "${LIBRIME_SOURCE_DIR}/include"
  "${LIBRIME_BUILD_DIR}/src"
  "${BOOST_INCLUDE_DIR}")
target_link_libraries(skt_ime PRIVATE "${RIME_LIBRARY}")
set_target_properties(skt_ime PROPERTIES
  PREFIX "lib"
  OUTPUT_NAME "rime-skt_ime"
  LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/rime-plugins"
  RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/rime-plugins")
if(APPLE)
  set_target_properties(skt_ime PROPERTIES SUFFIX ".dylib")
endif()
