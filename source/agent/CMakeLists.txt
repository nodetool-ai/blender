# SPDX-FileCopyrightText: 2026 NodeTool Contributors
#
# SPDX-License-Identifier: GPL-2.0-or-later

# Standalone experimental executable. Reuse Blender's internal libraries, but
# deliberately do not link creator or invoke WM/Python/scene evaluation.
add_executable(blender-agent main.cc geometry.cc glb.cc)
target_link_libraries(blender-agent PRIVATE
  bf::geometry
  bf::blenkernel
  bf::blenlib
  bf::dna
  bf::intern::clog
  bf::intern::guardedalloc
  bf::extern::json
)
if(UNIX AND NOT APPLE)
  target_link_libraries(blender-agent PRIVATE bf_intern_libc_compat)
endif()
setup_platform_linker_flags(blender-agent)
setup_platform_linker_libs(blender-agent)
set_target_properties(blender-agent PROPERTIES
  RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin"
)

# A truly smaller dependency experiment: Blender's exact Boolean library
# operates on IMeshArena directly, without BKE or the application libraries.
if(WITH_GMP)
  add_executable(blender-agent-kernel kernel_probe.cc)
  target_compile_definitions(blender-agent-kernel PRIVATE WITH_GMP)
  target_link_libraries(blender-agent-kernel PRIVATE
    bf::blenlib
    bf::intern::clog
    bf::intern::guardedalloc
    bf::dependencies::optional::gmp
  )
  if(UNIX AND NOT APPLE)
    target_link_libraries(blender-agent-kernel PRIVATE bf_intern_libc_compat)
  endif()
  setup_platform_linker_flags(blender-agent-kernel)
  setup_platform_linker_libs(blender-agent-kernel)
  set_target_properties(blender-agent-kernel PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin"
  )
endif()

if(WITH_GMP)
  add_executable(blender-agent-lite main.cc geometry_exact.cc glb.cc)
  target_compile_definitions(blender-agent-lite PRIVATE WITH_GMP AGENT_DEFAULT_EXACT)
  target_include_directories(blender-agent-lite PRIVATE ../blender/geometry)
  target_link_libraries(blender-agent-lite PRIVATE
    bf::blenlib
    bf::intern::clog
    bf::intern::guardedalloc
    bf::dependencies::optional::gmp
    bf::extern::json
  )
  if(UNIX AND NOT APPLE)
    target_link_libraries(blender-agent-lite PRIVATE bf_intern_libc_compat)
  endif()
  setup_platform_linker_flags(blender-agent-lite)
  setup_platform_linker_libs(blender-agent-lite)
  set_target_properties(blender-agent-lite PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin"
  )
endif()
