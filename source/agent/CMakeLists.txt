# SPDX-FileCopyrightText: 2026 NodeTool Contributors
#
# SPDX-License-Identifier: GPL-2.0-or-later

# Standalone experimental executable. Reuse Blender's internal libraries, but
# deliberately do not link creator or invoke WM/Python/scene evaluation.
add_executable(blender-agent main.cc geometry.cc)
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
