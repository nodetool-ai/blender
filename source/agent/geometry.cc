// SPDX-FileCopyrightText: 2026 NodeTool Contributors
// SPDX-License-Identifier: GPL-2.0-or-later
#include "geometry.hh"

#include <algorithm>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <limits>
#include <numbers>
#include <stdexcept>
#include <vector>

#include "BKE_cpp_types.hh"
#include "BKE_idprop.hh"
#include "BKE_idtype.hh"
#include "BKE_lib_id.hh"
#include "BLI_math_matrix.hh"
#include "BLI_task_c.hh"
#include "BLI_threads.hh"
#include "CLG_log.h"
#include "DNA_mesh_types.h"
#include "GEO_mesh_primitive_cuboid.hh"
#include "GEO_mesh_primitive_cylinder_cone.hh"

namespace blender::agent {

Runtime::Runtime()
{
  CLG_init();
  CLG_output_set(stderr);
  BLI_threadapi_init();
  BLI_task_scheduler_init();
  BKE_cpp_types_init();
  BKE_idtype_init();
  IDP_struct_type_init();
}

Runtime::~Runtime()
{
  IDP_struct_type_exit();
  BLI_task_scheduler_exit();
  BLI_threadapi_exit();
  CLG_exit();
}

static MeshRef own(Mesh *mesh)
{
  if (!mesh) {
    throw std::runtime_error("Blender returned no mesh");
  }
  return MeshRef(mesh, [](const Mesh *m) { BKE_id_free(nullptr, const_cast<Mesh *>(m)); });
}

static bool positive(float value)
{
  return std::isfinite(value) && value > 0 && value <= 1.0e6f;
}

MeshRef box(const float3 &size)
{
  if (!positive(size.x) || !positive(size.y) || !positive(size.z)) {
    throw std::runtime_error("box dimensions must be finite and positive");
  }
  return own(geometry::create_cuboid_mesh(size, 2, 2, 2));
}

MeshRef cylinder(float radius, float height, int segments)
{
  if (!positive(radius) || !positive(height) || segments < 3 || segments > 512) {
    throw std::runtime_error("invalid cylinder dimensions or segment count");
  }
  geometry::ConeAttributeOutputs attrs;
  return own(geometry::create_cylinder_or_cone_mesh(radius,
                                                    radius,
                                                    height,
                                                    segments,
                                                    1,
                                                    1,
                                                    geometry::ConeFillType::NGon,
                                                    attrs));
}

MeshRef difference(const Part &base, const std::vector<Part> &cutters,
                   geometry::boolean::Solver solver)
{
  if (cutters.empty() || cutters.size() > 256) {
    throw std::runtime_error("difference requires 1–256 cutters");
  }
  const int count = int(cutters.size()) + 1;
  Array<const Mesh *> meshes(count);
  Array<float4x4> transforms(count, float4x4::identity());
  Array<Array<short>> remaps(count);
  meshes[0] = base.mesh.get();
  for (int i = 1; i < count; ++i) {
    meshes[i] = cutters[i - 1].mesh.get();
    transforms[i].location() = cutters[i - 1].at - base.at;
  }
  geometry::boolean::BooleanOpParameters params{geometry::boolean::Operation::Difference};
  /* Operands are closed primitives or previously checked results. Avoid
   * assuming absence of overlap/nesting between the multiple cutters. */
  params.no_self_intersections = false;
  params.no_nested_components = false;
  geometry::boolean::BooleanError error;
  Mesh *result = geometry::boolean::mesh_boolean(
      meshes, transforms, remaps, params, solver, nullptr, &error);
  if (error.type != geometry::boolean::BooleanErrorType::NoError || !result) {
    if (result) {
      BKE_id_free(nullptr, result);
    }
    throw std::runtime_error("Blender Boolean failed, error " + std::to_string(int(error.type)));
  }
  return own(result);
}

Json inspect(const Part &part)
{
  const Mesh &m = *part.mesh;
  const auto pos = m.vert_positions();
  const auto corners = m.corner_verts();
  const auto tris = m.corner_tris();
  std::vector<int> uses(m.edges_num, 0);
  for (const int edge : m.corner_edges()) {
    if (edge < 0 || edge >= m.edges_num) {
      throw std::runtime_error("invalid mesh edge index");
    }
    ++uses[edge];
  }
  int boundary = 0, non_manifold = 0;
  for (const int use : uses) {
    boundary += use == 1;
    non_manifold += use != 2;
  }
  double volume6 = 0;
  for (const int3 &tri : tris) {
    const float3 a = pos[corners[tri[0]]], b = pos[corners[tri[1]]],
                 c = pos[corners[tri[2]]];
    volume6 += double(a.x) * (double(b.y)*c.z - double(b.z)*c.y) +
               double(a.y) * (double(b.z)*c.x - double(b.x)*c.z) +
               double(a.z) * (double(b.x)*c.y - double(b.y)*c.x);
  }
  Json bounds = nullptr;
  if (!pos.is_empty()) {
    float3 lo = pos.first(), hi = pos.first();
    for (const float3 &v : pos) {
      for (int i = 0; i < 3; ++i) {
        if (!std::isfinite(v[i])) {
          throw std::runtime_error("nonfinite mesh coordinate");
        }
        lo[i] = std::min(lo[i], v[i]);
        hi[i] = std::max(hi[i], v[i]);
      }
    }
    bounds = {{lo.x+part.at.x, lo.y+part.at.y, lo.z+part.at.z},
              {hi.x+part.at.x, hi.y+part.at.y, hi.z+part.at.z}};
  }
  return {{"vertices", m.verts_num}, {"edges", m.edges_num}, {"faces", m.faces_num},
          {"triangles", tris.size()}, {"bounds", bounds},
          {"boundary_edges", boundary}, {"non_manifold_edges", non_manifold},
          {"closed_edges", m.faces_num > 0 && non_manifold == 0},
          {"signed_volume", volume6 / 6.0}};
}

/* Minimal glTF 2.0 triangle mesh export, using Blender's tessellation.
 * Encode in little endian and convert Blender's Z-up to glTF's Y-up. */
static void append_u32(std::vector<char> &bytes, uint32_t v)
{
  for (int i = 0; i < 4; ++i) {
    bytes.push_back(char((v >> (8*i)) & 0xff));
  }
}

void export_glb(const Part &part, const std::string &path)
{
  const auto positions = part.mesh->vert_positions();
  const auto tris = part.mesh->corner_tris();
  const auto corners = part.mesh->corner_verts();
  if (positions.is_empty() || tris.is_empty()) {
    throw std::runtime_error("cannot export an empty mesh");
  }
  std::vector<char> bin;
  float3 lo(std::numeric_limits<float>::max()), hi(-std::numeric_limits<float>::max());
  for (const float3 &p : positions) {
    const float3 v(p.x, p.z, -p.y);
    for (int i = 0; i < 3; ++i) {
      lo[i] = std::min(lo[i], v[i]);
      hi[i] = std::max(hi[i], v[i]);
      append_u32(bin, std::bit_cast<uint32_t>(v[i]));
    }
  }
  const size_t index_offset = bin.size();
  for (const int3 &tri : tris) {
    for (int i = 0; i < 3; ++i) {
      append_u32(bin, uint32_t(corners[tri[i]]));
    }
  }
  Json doc = {
    {"asset", {{"version", "2.0"}, {"generator", "blender-agent"}}},
    {"scene", 0}, {"scenes", Json::array({{{"nodes", {0}}}})},
    {"nodes", Json::array({{{"mesh", 0},
      {"translation", {part.at.x, part.at.z, -part.at.y}}}})},
    {"meshes", Json::array({{{"primitives", Json::array({
      {{"attributes", {{"POSITION", 0}}}, {"indices", 1}}})}}})},
    {"buffers", Json::array({{{"byteLength", bin.size()}}})},
    {"bufferViews", Json::array({
      {{"buffer", 0}, {"byteOffset", 0}, {"byteLength", index_offset}, {"target", 34962}},
      {{"buffer", 0}, {"byteOffset", index_offset}, {"byteLength", bin.size()-index_offset},
       {"target", 34963}}})},
    {"accessors", Json::array({
      {{"bufferView", 0}, {"componentType", 5126}, {"count", positions.size()},
       {"type", "VEC3"}, {"min", {lo.x,lo.y,lo.z}}, {"max", {hi.x,hi.y,hi.z}}},
      {{"bufferView", 1}, {"componentType", 5125}, {"count", tris.size()*3},
       {"type", "SCALAR"}}})}
  };
  std::string json = doc.dump();
  while (json.size() % 4) json.push_back(' ');
  const size_t total = 12 + 8 + json.size() + 8 + bin.size();
  if (total > std::numeric_limits<uint32_t>::max()) {
    throw std::runtime_error("GLB exceeds 4 GiB");
  }
  std::vector<char> header;
  append_u32(header, 0x46546c67);
  append_u32(header, 2);
  append_u32(header, uint32_t(total));
  append_u32(header, uint32_t(json.size()));
  append_u32(header, 0x4e4f534a);
  std::ofstream out(path, std::ios::binary);
  out.write(header.data(), header.size());
  out.write(json.data(), json.size());
  header.clear();
  append_u32(header, uint32_t(bin.size()));
  append_u32(header, 0x004e4942);
  out.write(header.data(), header.size());
  out.write(bin.data(), bin.size());
  out.close();
  if (!out) throw std::runtime_error("GLB write failed");
}

Json benchmark(geometry::boolean::Solver solver, int repetitions)
{
  using Clock = std::chrono::steady_clock;
  Json results = Json::array();
  for (int n : {1, 20, 100}) {
    Part base{box({80, 40, 6})};
    MeshRef prototype = cylinder(1.0f, 10.0f, 32);
    std::vector<Part> cutters;
    for (int i = 0; i < n; ++i) {
      cutters.push_back({prototype, {float(i%10)*6-27, float(i/10)*3.5f-15.75f, 0}});
    }
    std::vector<double> times;
    Json metrics;
    for (int run = -1; run < repetitions; ++run) {
      const auto t = Clock::now();
      Part result{difference(base, cutters, solver)};
      double ms = std::chrono::duration<double, std::milli>(Clock::now()-t).count();
      metrics = inspect(result);
      if (run >= 0) times.push_back(ms);
      const double pi = std::numbers::pi_v<double>;
      const double expected = 80*40*6 - n*6*16*std::sin(2*pi/32);
      if (!metrics.at("closed_edges").get<bool>() ||
          std::abs(std::abs(metrics.at("signed_volume").get<double>())-expected) > 0.1) {
        throw std::runtime_error("benchmark output failed closed-edge/volume verification");
      }
    }
    std::sort(times.begin(), times.end());
    results.push_back({{"holes", n}, {"median_ms", times[times.size()/2]},
                       {"samples_ms", times}, {"geometry", metrics}});
  }
  return results;
}
}  // namespace blender::agent
