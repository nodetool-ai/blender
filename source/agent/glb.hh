// SPDX-FileCopyrightText: 2026 NodeTool Contributors
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <string>
#include <vector>
#include "BLI_math_vector_types.hh"
namespace blender::agent {
void write_glb(const std::vector<float3> &positions, const std::vector<int3> &tris,
               const float3 &at, const std::string &path);
}
