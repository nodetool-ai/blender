// SPDX-FileCopyrightText: 2026 NodeTool Contributors
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <memory>
#include <string>
#include <vector>

#include "BLI_math_vector_types.hh"
#include "GEO_mesh_boolean.hh"
#include "json.hpp"

namespace blender::agent {
using Json = nlohmann::json;
struct Geometry;
using MeshRef = std::shared_ptr<const Geometry>;

struct Part {
  MeshRef mesh;
  float3 at{0.0f};
};

/* Initialize only the services required by the detached geometry API.
 * One runtime per process; all mesh owners must die before its destructor. */
class Runtime {
 public:
  Runtime();
  ~Runtime();
  Runtime(const Runtime &) = delete;
  Runtime &operator=(const Runtime &) = delete;
};

MeshRef box(const float3 &size);
MeshRef cylinder(float radius, float height, int segments);
MeshRef difference(const Part &base, const std::vector<Part> &cutters,
                   geometry::boolean::Solver solver);
Json inspect(const Part &part);
void export_glb(const Part &part, const std::string &path);
Json benchmark(geometry::boolean::Solver solver, int repetitions);
}  // namespace blender::agent
