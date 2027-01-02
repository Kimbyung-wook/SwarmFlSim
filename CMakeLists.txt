cmake_minimum_required(VERSION 3.24)
project(swarm_flight VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

option(SWARM_BUILD_TESTS "Build tests" ON)
option(SWARM_BUS_WITH_DDS "Enable optional Eclipse Cyclone DDS backend for A-GRA MA L1 (DEC-142)" OFF)
if(SWARM_BUS_WITH_DDS)
  enable_language(C)
endif()

if(MSVC)
  add_compile_options(/W4 /permissive- /utf-8)
else()
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# 의존성은 툴체인에 묶지 않는다 (DEC-022).
# vcpkg, MSYS2(pacman), 리눅스 배포판 패키지 모두 find_package로 찾는다.
# 배포판 패키지 중 CMake 설정 파일이 없는 경우를 위해 FindProtobuf 모듈로 한 번 더 찾는다.
find_package(Protobuf CONFIG QUIET)
if(NOT Protobuf_FOUND)
  find_package(Protobuf MODULE REQUIRED)
endif()
message(STATUS "Protobuf ${Protobuf_VERSION}")

if(SWARM_BUILD_TESTS)
  enable_testing()
endif()

# WP0 계약 (DEC-148 도메인 중심 소스 배치, binary_dir 하위 호환 유지)
add_subdirectory(interfaces/proto proto)
add_subdirectory(interfaces/api/cpp api/cpp)
add_subdirectory(simulator/bus bus)

# WP별 C++ 모듈 (DEC-021, DEC-148)
set(_SWARM_CPP_MODULES
  "simulator/core=core"
  "simulator/dynamics=dynamics"
  "simulator/datalink=datalink"
  "simulator/logger=logger"
  "simulator/payload=payload"
  "mission_autonomy/agent=agent"
)
foreach(_pair IN LISTS _SWARM_CPP_MODULES)
  string(REPLACE "=" ";" _parts "${_pair}")
  list(GET _parts 0 _src_dir)
  list(GET _parts 1 _bin_dir)
  if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/${_src_dir}/CMakeLists.txt")
    add_subdirectory("${_src_dir}" "${_bin_dir}")
  endif()
endforeach()
