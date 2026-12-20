// SPDX-FileCopyrightText: 2026 NodeTool Contributors
// SPDX-License-Identifier: GPL-2.0-or-later
#include "glb.hh"
#include "json.hpp"
#include <algorithm>
#include <bit>
#include <fstream>
#include <limits>
#include <stdexcept>
namespace blender::agent {
using Json = nlohmann::json;
/* Minimal glTF 2.0 triangle mesh export, using Blender's tessellation.
 * Encode in little endian and convert Blender's Z-up to glTF's Y-up. */
static void append_u32(std::vector<char> &bytes, uint32_t v)
{
  for (int i = 0; i < 4; ++i) {
    bytes.push_back(char((v >> (8*i)) & 0xff));
  }
}

void write_glb(const std::vector<float3> &positions, const std::vector<int3> &tris,
               const float3 &at, const std::string &path)
{
  if (positions.empty() || tris.empty()) {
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
      append_u32(bin, uint32_t(tri[i]));
    }
  }
  Json doc = {
    {"asset", {{"version", "2.0"}, {"generator", "blender-agent"}}},
    {"scene", 0}, {"scenes", Json::array({{{"nodes", {0}}}})},
    {"nodes", Json::array({{{"mesh", 0},
      {"translation", {at.x, at.z, -at.y}}}})},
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

} // namespace blender::agent
