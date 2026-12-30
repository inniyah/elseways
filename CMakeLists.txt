# CMake build for Harmos (Linux / *BSD).
#
# Quick start:
#   cmake -S . -B build
#   cmake --build build -j
#   cmake --install build --strip     # installs to bin/<platform>/ for harmos.sh
#
# The traditional src/Makefile keeps working; both build systems can coexist.

cmake_minimum_required(VERSION 3.16)
project(Harmos LANGUAGES C CXX)

# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------
option(HARMOS_SYSTEM_ENET "Link against the system ENet library instead of the bundled copy" OFF)
option(HARMOS_PCH "Use precompiled headers" ON)
option(HARMOS_LTO "Enable link-time optimisation in non-debug builds" ON)
option(HARMOS_BUILD_TESSFONT "Build the tessfont font conversion tool (needs FreeType)" OFF)
option(HARMOS_SYSTEM_LUA "Link against the system's Lua 5.4 instead of the bundled copy (src/lua)" OFF)
# What one makes the game with, left out of a build for players (-DHARMOS_DEV=OFF):
# the control channel (--control), the command line, edit mode, the debug
# actions and their keys (config/dev.cfg), the time meter's key
option(HARMOS_DEV "Build with the developers' tools" ON)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
    set_property(CACHE CMAKE_BUILD_TYPE PROPERTY STRINGS Debug Release RelWithDebInfo MinSizeRel)
endif()

# Install next to harmos.sh by default, so `cmake --install` behaves like `make install`.
if(CMAKE_INSTALL_PREFIX_INITIALIZED_TO_DEFAULT)
    set(CMAKE_INSTALL_PREFIX "${CMAKE_CURRENT_SOURCE_DIR}" CACHE PATH "Install prefix" FORCE)
endif()

set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS ON)

# Match the optimisation level of the original Makefile (-O3, assertions kept).
set(CMAKE_CXX_FLAGS_RELEASE "-O3")
set(CMAKE_C_FLAGS_RELEASE "-O2")

set(SRC "${CMAKE_CURRENT_SOURCE_DIR}/src")

# ---------------------------------------------------------------------------
# Platform
# ---------------------------------------------------------------------------
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    set(HARMOS_PLATFORM unix)
elseif(CMAKE_SYSTEM_NAME MATCHES "BSD|DragonFly")
    set(HARMOS_PLATFORM bsd)
elseif(CMAKE_SYSTEM_NAME STREQUAL "SunOS")
    set(HARMOS_PLATFORM sun)
else()
    message(WARNING "Untested platform '${CMAKE_SYSTEM_NAME}'; on Windows use src/windows/harmos.cbp")
    set(HARMOS_PLATFORM unk)
endif()

if(CMAKE_SIZEOF_VOID_P EQUAL 8)
    set(HARMOS_BITS 64)
else()
    set(HARMOS_BITS 32)
endif()

# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------
find_package(PkgConfig REQUIRED)
# SDL3_mixer needs SDL 3.4
pkg_check_modules(SDL3 REQUIRED IMPORTED_TARGET sdl3>=3.4.0)
pkg_check_modules(SDL3_IMAGE REQUIRED IMPORTED_TARGET sdl3-image>=3.2.0)
pkg_check_modules(SDL3_MIXER REQUIRED IMPORTED_TARGET sdl3-mixer>=3.2.0)
# Lua 5.4 for game scripts: the bundled copy (src/lua, 5.4.7), or the
# system's (distributions name its pkg-config file differently)
if(HARMOS_SYSTEM_LUA)
    pkg_search_module(LUA REQUIRED IMPORTED_TARGET lua5.4 lua-5.4 lua54 lua>=5.4)
    add_library(harmos_lua INTERFACE)
    target_link_libraries(harmos_lua INTERFACE PkgConfig::LUA)
else()
    file(GLOB HARMOS_LUA_SOURCES ${CMAKE_CURRENT_SOURCE_DIR}/src/lua/*.c)
    add_library(harmos_lua STATIC ${HARMOS_LUA_SOURCES})
    target_include_directories(harmos_lua PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/src/lua)
    # the os library's POSIX functions; no C modules loaded at run time
    if(UNIX)
        target_compile_definitions(harmos_lua PRIVATE LUA_USE_POSIX)
    endif()
    find_library(MATH_LIBRARY m)
    if(MATH_LIBRARY)
        target_link_libraries(harmos_lua PUBLIC ${MATH_LIBRARY})
    endif()
endif()
find_package(ZLIB REQUIRED)
set(OpenGL_GL_PREFERENCE GLVND)
find_package(OpenGL REQUIRED)

set(HARMOS_PLATFORM_LIBS "")
if(HARMOS_PLATFORM STREQUAL "unix")
    find_library(RT_LIBRARY rt)
    if(RT_LIBRARY)
        list(APPEND HARMOS_PLATFORM_LIBS ${RT_LIBRARY})
    endif()
elseif(HARMOS_PLATFORM STREQUAL "sun")
    list(APPEND HARMOS_PLATFORM_LIBS socket nsl)
endif()

# ---------------------------------------------------------------------------
# ENet (bundled or system)
# ---------------------------------------------------------------------------
if(HARMOS_SYSTEM_ENET)
    pkg_check_modules(ENET REQUIRED IMPORTED_TARGET libenet)
    add_library(harmos_enet INTERFACE)
    target_link_libraries(harmos_enet INTERFACE PkgConfig::ENET)
else()
    # Feature detection equivalent to src/check_enet.sh
    include(CheckFunctionExists)
    include(CheckStructHasMember)
    include(CheckTypeSize)

    check_function_exists(gethostbyaddr_r HAS_GETHOSTBYADDR_R)
    check_function_exists(gethostbyname_r HAS_GETHOSTBYNAME_R)
    check_function_exists(poll HAS_POLL)
    check_function_exists(fcntl HAS_FCNTL)
    check_function_exists(inet_pton HAS_INET_PTON)
    check_function_exists(inet_ntop HAS_INET_NTOP)
    check_struct_has_member("struct msghdr" msg_flags "sys/types.h;sys/socket.h" HAS_MSGHDR_FLAGS LANGUAGE C)
    set(CMAKE_EXTRA_INCLUDE_FILES "sys/types.h;sys/socket.h")
    check_type_size(socklen_t HAS_SOCKLEN_T LANGUAGE C)
    unset(CMAKE_EXTRA_INCLUDE_FILES)

    add_library(harmos_enet STATIC
        ${SRC}/enet/callbacks.c
        ${SRC}/enet/compress.c
        ${SRC}/enet/host.c
        ${SRC}/enet/list.c
        ${SRC}/enet/packet.c
        ${SRC}/enet/peer.c
        ${SRC}/enet/protocol.c
        ${SRC}/enet/unix.c
        ${SRC}/enet/win32.c
    )
    target_include_directories(harmos_enet PUBLIC ${SRC}/enet/include)
    foreach(def HAS_GETHOSTBYADDR_R HAS_GETHOSTBYNAME_R HAS_POLL HAS_FCNTL
                HAS_INET_PTON HAS_INET_NTOP HAS_MSGHDR_FLAGS)
        if(${def})
            target_compile_definitions(harmos_enet PRIVATE ${def})
        endif()
    endforeach()
    if(HAVE_HAS_SOCKLEN_T)
        target_compile_definitions(harmos_enet PRIVATE HAS_SOCKLEN_T)
    endif()
endif()

# ---------------------------------------------------------------------------
# Common compile settings (same flags as src/includes.mk)
# ---------------------------------------------------------------------------
include(CheckCXXCompilerFlag)

add_library(harmos_common INTERFACE)
target_include_directories(harmos_common INTERFACE ${SRC}/shared ${SRC}/engine)
target_compile_options(harmos_common INTERFACE
    $<$<COMPILE_LANGUAGE:CXX>:-fsigned-char -ffast-math -fno-exceptions -fno-rtti>
    $<$<COMPILE_LANGUAGE:CXX>:-Wall -Wextra -Wimplicit-fallthrough -Wno-unused-parameter>
)
foreach(flag -Wlogical-op -Wduplicated-cond -Wduplicated-branches -Wno-cast-function-type)
    string(MAKE_C_IDENTIFIER "HAVE_FLAG${flag}" var)
    check_cxx_compiler_flag(${flag} ${var})
    if(${var})
        target_compile_options(harmos_common INTERFACE $<$<COMPILE_LANGUAGE:CXX>:${flag}>)
    endif()
endforeach()
target_link_libraries(harmos_common INTERFACE
    harmos_enet
    PkgConfig::SDL3 PkgConfig::SDL3_IMAGE PkgConfig::SDL3_MIXER harmos_lua
)
if(HARMOS_DEV)
    target_compile_definitions(harmos_common INTERFACE HARMOS_DEV=1)
else()
    target_compile_definitions(harmos_common INTERFACE HARMOS_DEV=0)
endif()

# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------
set(SHARED_SOURCES
    shared/crypto.cpp shared/geom.cpp shared/glemu.cpp
    shared/stream.cpp shared/tools.cpp shared/zip.cpp
)
set(ENGINE_SOURCES
    engine/aa.cpp engine/bih.cpp engine/blend.cpp engine/client.cpp
    engine/command.cpp engine/console.cpp engine/control.cpp engine/luascript.cpp engine/meter.cpp engine/dynlight.cpp engine/grass.cpp
    engine/light.cpp engine/main.cpp engine/gamepad.cpp engine/material.cpp engine/movie.cpp
    engine/normal.cpp engine/octa.cpp engine/octaedit.cpp engine/octarender.cpp
    engine/pvs.cpp engine/physics.cpp engine/rendergl.cpp engine/renderlights.cpp
    engine/rendermodel.cpp engine/renderparticles.cpp engine/rendersky.cpp
    engine/rendertext.cpp engine/renderva.cpp engine/server.cpp
    engine/serverbrowser.cpp engine/shader.cpp engine/stain.cpp engine/sound.cpp engine/surfaces.cpp
    engine/cutcap.cpp
    engine/texture.cpp engine/ui.cpp engine/water.cpp engine/world.cpp
    engine/worldio.cpp
)
set(RPG_SOURCES
    rpggame/rpg.cpp rpggame/rpgaction.cpp rpggame/rpgactors.cpp rpggame/rpgroutes.cpp rpggame/rpgai.cpp rpggame/rpgcamera.cpp
    rpggame/rpgchar.cpp rpggame/rpgconfig.cpp rpggame/rpgcontainer.cpp
    rpggame/rpgeffect.cpp rpggame/rpgentities.cpp rpggame/rpginventory.cpp rpggame/rpggui.cpp
    rpggame/rpghud.cpp rpggame/rpgio.cpp rpggame/rpgitem.cpp rpggame/rpgobstacle.cpp
    rpggame/rpgplatform.cpp rpggame/rpgproj.cpp rpggame/rpgscript.cpp
    rpggame/rpgstats.cpp rpggame/rpgstatus.cpp rpggame/rpgstubs.cpp
    rpggame/rpgrender.cpp rpggame/rpgreserved.cpp rpggame/rpgrules.cpp rpggame/rpgtest.cpp
    rpggame/rpgtrigger.cpp rpggame/rpgview.cpp rpggame/waypoint.cpp
)
list(TRANSFORM SHARED_SOURCES PREPEND "${SRC}/")
list(TRANSFORM ENGINE_SOURCES PREPEND "${SRC}/")
list(TRANSFORM RPG_SOURCES PREPEND "${SRC}/")

# One object library per precompiled header, mirroring the Makefile:
# shared/*.cpp -> cube.h, engine/*.cpp -> engine.h, rpggame/*.cpp -> rpggame.h
add_library(harmos_shared OBJECT ${SHARED_SOURCES})
add_library(harmos_engine OBJECT ${ENGINE_SOURCES})
add_library(harmos_rpg OBJECT ${RPG_SOURCES})
target_include_directories(harmos_rpg PRIVATE ${SRC}/rpggame)
foreach(t harmos_shared harmos_engine harmos_rpg)
    target_link_libraries(${t} PRIVATE harmos_common)
endforeach()

if(HARMOS_PCH)
    target_precompile_headers(harmos_shared PRIVATE ${SRC}/shared/cube.h)
    target_precompile_headers(harmos_engine PRIVATE ${SRC}/engine/engine.h)
    target_precompile_headers(harmos_rpg PRIVATE ${SRC}/rpggame/rpggame.h)
endif()

add_executable(harmos
    $<TARGET_OBJECTS:harmos_shared>
    $<TARGET_OBJECTS:harmos_engine>
    $<TARGET_OBJECTS:harmos_rpg>
)
target_link_libraries(harmos PRIVATE
    harmos_common
    ZLIB::ZLIB OpenGL::GL
    ${HARMOS_PLATFORM_LIBS}
)

# Name the binary the way harmos.sh expects: harmos64.bin (release) / harmos64.dbg (debug)
if(CMAKE_BUILD_TYPE STREQUAL "Debug")
    set(HARMOS_SUFFIX ".dbg")
else()
    set(HARMOS_SUFFIX ".bin")
endif()
set_target_properties(harmos PROPERTIES
    OUTPUT_NAME "harmos${HARMOS_BITS}"
    SUFFIX "${HARMOS_SUFFIX}"
)

# ---------------------------------------------------------------------------
# Link-time optimisation
# ---------------------------------------------------------------------------
if(HARMOS_LTO AND NOT CMAKE_BUILD_TYPE STREQUAL "Debug")
    include(CheckIPOSupported)
    check_ipo_supported(RESULT HARMOS_IPO_OK OUTPUT HARMOS_IPO_MSG LANGUAGES CXX)
    if(HARMOS_IPO_OK)
        foreach(t harmos_shared harmos_engine harmos_rpg harmos)
            set_property(TARGET ${t} PROPERTY INTERPROCEDURAL_OPTIMIZATION ON)
        endforeach()
    else()
        message(STATUS "LTO not supported: ${HARMOS_IPO_MSG}")
    endif()
endif()

# ---------------------------------------------------------------------------
# Optional: tessfont
# ---------------------------------------------------------------------------
if(HARMOS_BUILD_TESSFONT)
    find_package(Freetype REQUIRED)
    add_executable(tessfont ${SRC}/shared/tessfont.c)
    set_source_files_properties(${SRC}/shared/tessfont.c PROPERTIES LANGUAGE CXX)
    target_link_libraries(tessfont PRIVATE Freetype::Freetype ZLIB::ZLIB)
endif()

# ---------------------------------------------------------------------------
# Install: bin/<platform>/harmos<bits>.<suffix>, where harmos.sh looks for it
# ---------------------------------------------------------------------------
install(TARGETS harmos RUNTIME DESTINATION "bin/${HARMOS_PLATFORM}")

message(STATUS "Harmos: ${CMAKE_BUILD_TYPE} build, binary harmos${HARMOS_BITS}${HARMOS_SUFFIX} -> ${CMAKE_INSTALL_PREFIX}/bin/${HARMOS_PLATFORM}")
if(HARMOS_SYSTEM_ENET)
    set(_enet system)
else()
    set(_enet bundled)
endif()
message(STATUS "Harmos: ENet=${_enet} PCH=${HARMOS_PCH} LTO=${HARMOS_LTO}")
